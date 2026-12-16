import csv
from django.contrib import messages
from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Case, IntegerField, Value, When
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods

from .ai_service import (
    decompose_task,
    parse_smart_task,
    score_task_priority,
    semantic_search_tasks,
)
from .models import Subtask, Task


def _is_htmx(request) -> bool:
    return request.headers.get("HX-Request") == "true"


def _compute_stats(task_iterable):
    items = list(task_iterable)
    total = len(items)
    completed = sum(1 for t in items if t.status == "completed")
    pending = total - completed
    return total, completed, pending


def login_view(request):
    """Login page."""
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        user = authenticate(request, username=username, password=password)
        if user is not None:
            auth_login(request, user)
            next_url = request.GET.get("next") or request.POST.get("next")
            if next_url and url_has_allowed_host_and_scheme(
                url=next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect("tasks:task-list")
        messages.error(request, "Invalid username or password.")
    return render(request, "tasks/login.html")


def logout_view(request):
    """Logout view."""
    auth_logout(request)
    messages.info(request, "You have been logged out.")
    return redirect("tasks:login")


@login_required
def task_list(request):
    """Main task board with keyword/semantic search, status filter, and priority ordering."""
    query = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()
    sort_by = request.GET.get("sort", "priority").strip()
    use_semantic = request.GET.get("semantic", "1").strip() == "1"

    base_qs = Task.objects.filter(user=request.user).prefetch_related("subtasks")

    if sort_by == "recent":
        base_qs = base_qs.order_by("-created_at")
    else:
        priority_order = Case(
            When(priority="urgent", then=Value(1)),
            When(priority="high", then=Value(2)),
            When(priority="medium", then=Value(3)),
            When(priority="low", then=Value(4)),
            default=Value(5),
            output_field=IntegerField(),
        )
        base_qs = base_qs.annotate(priority_rank=priority_order).order_by(
            "priority_rank", "-importance_score", "-urgency_score", "-created_at"
        )

    if status_filter in ("pending", "completed"):
        base_qs = base_qs.filter(status=status_filter)

    if query:
        if use_semantic:
            tasks = semantic_search_tasks(query, base_qs)
        else:
            tasks = list(base_qs.filter(title__icontains=query))
    else:
        tasks = list(base_qs)

    total, completed, pending = _compute_stats(tasks)

    context = {
        "tasks": tasks,
        "total": total,
        "completed": completed,
        "pending": pending,
        "query": query,
        "status_filter": status_filter,
        "sort_by": sort_by,
        "use_semantic": use_semantic,
    }
    return render(request, "tasks/task_list.html", context)


@login_required
@transaction.atomic
def create_task(request):
    """Create a task from standard form input and score its priority."""
    if request.method == "POST":
        title = request.POST.get("title", "").strip()
        description = request.POST.get("description", "").strip()
        tags = request.POST.get("tags", "").strip()

        if not title:
            messages.error(request, "Please provide a task title.")
            return redirect("tasks:task-list")

        scored = score_task_priority(title=title, description=description)

        task = Task.objects.create(
            user=request.user,
            title=title,
            description=description,
            tags=tags,
            status="pending",
            priority=scored["priority"],
            urgency_score=scored["urgency_score"],
            importance_score=scored["importance_score"],
        )

        messages.success(
            request,
            f'Task "{task.title}" created ({task.get_priority_display()} priority).',
        )
        return redirect("tasks:task-detail", pk=task.pk)

    return redirect("tasks:task-list")


@login_required
@transaction.atomic
def smart_create_task(request):
    """Parse natural language into structured fields, score priority, and create a task."""
    if request.method == "POST":
        prompt_text = request.POST.get("smart_input", "").strip()
        if not prompt_text:
            messages.error(request, "Enter a natural-language description first.")
            return redirect("tasks:task-list")

        parsed = parse_smart_task(prompt_text)
        scored = score_task_priority(
            title=parsed["title"],
            description=parsed["description"],
            due_date=parsed["due_date"],
        )

        tags_str = ", ".join(parsed.get("tags") or [])

        task = Task.objects.create(
            user=request.user,
            title=parsed["title"],
            description=parsed["description"],
            due_date=parsed["due_date"],
            estimated_minutes=parsed["estimated_minutes"],
            tags=tags_str,
            status="pending",
            priority=scored["priority"],
            urgency_score=scored["urgency_score"],
            importance_score=scored["importance_score"],
        )

        messages.success(
            request,
            f'Smart task created: "{task.title}" ({task.get_priority_display()} priority).',
        )
        return redirect("tasks:task-detail", pk=task.pk)

    return redirect("tasks:task-list")


@login_required
def task_detail(request, pk):
    """Read-only task detail view showing title, description, priority, status, tags, due date, and subtasks."""
    task = get_object_or_404(Task, pk=pk, user=request.user)
    subtasks = task.subtasks.all()
    return render(
        request,
        "tasks/task_detail.html",
        {
            "task": task,
            "subtasks": subtasks,
        },
    )


@login_required
@transaction.atomic
def edit_task(request, pk):
    """Edit an existing task's title, description, status, priority, tags, and due date."""
    task = get_object_or_404(Task, pk=pk, user=request.user)

    if request.method == "POST":
        title = request.POST.get("title", "").strip()
        description = request.POST.get("description", "").strip()
        status = request.POST.get("status", task.status).strip()
        priority = request.POST.get("priority", task.priority).strip()
        tags = request.POST.get("tags", task.tags).strip()
        due_date_raw = request.POST.get("due_date", "").strip()

        if not title:
            messages.error(request, "Task title cannot be empty.")
            return redirect("tasks:task-detail", pk=task.pk)

        task.title = title
        task.description = description
        task.tags = tags

        if priority in dict(Task.PRIORITY_CHOICES):
            task.priority = priority

        if due_date_raw:
            try:
                from datetime import date

                task.due_date = date.fromisoformat(due_date_raw)
            except ValueError:
                messages.error(request, "Invalid due date format; kept previous due date.")
        elif "due_date" in request.POST:
            task.due_date = None

        if status in ("pending", "completed") and status != task.status:
            task.status = status
            task.completed_at = timezone.now() if status == "completed" else None

        task.save()
        messages.success(request, f'Task "{task.title}" updated.')
        return redirect("tasks:task-detail", pk=task.pk)

    return redirect("tasks:task-detail", pk=task.pk)


@login_required
@transaction.atomic
@require_http_methods(["POST"])
def delete_task(request, pk):
    """Delete a task owned by the current user."""
    task = get_object_or_404(Task, pk=pk, user=request.user)
    task_title = task.title
    task.delete()
    messages.success(request, f'Task "{task_title}" deleted.')
    return redirect("tasks:task-list")


@login_required
@require_http_methods(["POST"])
def task_toggle(request, pk):
    """Toggle task completion status with instant HTMX card + OOB stats update."""
    task = get_object_or_404(Task, pk=pk, user=request.user)
    task.status = "completed" if task.status == "pending" else "pending"
    task.completed_at = timezone.now() if task.status == "completed" else None
    task.save(update_fields=["status", "completed_at", "updated_at"])

    if _is_htmx(request):
        user_tasks = Task.objects.filter(user=request.user)
        total, completed, pending = _compute_stats(user_tasks)
        return render(
            request,
            "tasks/partials/task_card.html",
            {
                "task": task,
                "total": total,
                "completed": completed,
                "pending": pending,
                "oob_stats": True,
            },
        )

    return JsonResponse({
        "id": task.id,
        "status": task.status,
    })

@login_required
@transaction.atomic
@require_http_methods(["POST"])
def score_priority_view(request, pk):
    """Re-score urgency, importance, and priority level via AI."""
    task = get_object_or_404(Task, pk=pk, user=request.user)
    scored = score_task_priority(
        title=task.title,
        description=task.description,
        due_date=task.due_date,
    )
    task.urgency_score = scored["urgency_score"]
    task.importance_score = scored["importance_score"]
    task.priority = scored["priority"]
    task.save(update_fields=["urgency_score", "importance_score", "priority", "updated_at"])
    messages.success(
        request,
        f'Priority scored: {task.get_priority_display()} (Urgency {task.urgency_score}/10, Importance {task.importance_score}/10).',
    )
    return redirect("tasks:task-detail", pk=task.pk)


@login_required
@transaction.atomic
@require_http_methods(["POST"])
def decompose_task_view(request, pk):
    """Generate 3-5 concrete subtasks for a task using AI."""
    task = get_object_or_404(Task, pk=pk, user=request.user)
    steps = decompose_task(title=task.title, description=task.description)

    existing_count = task.subtasks.count()
    created_items = []
    for idx, step_title in enumerate(steps, start=1):
        subtask = Subtask.objects.create(
            task=task,
            title=step_title,
            order=existing_count + idx,
        )
        created_items.append(subtask)

    messages.success(request, f"Generated {len(created_items)} subtasks for \"{task.title}\".")
    return redirect("tasks:task-detail", pk=task.pk)


@login_required
@require_http_methods(["POST"])
def toggle_subtask(request, subtask_pk):
    """Toggle completion on a single subtask."""
    subtask = get_object_or_404(Subtask, pk=subtask_pk, task__user=request.user)
    subtask.is_completed = not subtask.is_completed
    subtask.save(update_fields=["is_completed"])
    return redirect("tasks:task-detail", pk=subtask.task.pk)

@login_required
@transaction.atomic
@require_http_methods(["POST"])
def add_subtask(request, pk):
    """Manually add a custom subtask to a task owned by the current user."""
    task = get_object_or_404(Task, pk=pk, user=request.user)
    title = request.POST.get("title", "").strip()

    if not title:
        messages.error(request, "Please enter a subtask title.")
        return redirect("tasks:task-detail", pk=task.pk)

    next_order = task.subtasks.count() + 1
    Subtask.objects.create(
        task=task,
        title=title,
        order=next_order,
    )
    messages.success(request, f'Added subtask "{title}".')
    return redirect("tasks:task-detail", pk=task.pk)


@login_required
def export_csv(request):
    """Export all tasks for the current user as CSV."""
    tasks = Task.objects.filter(user=request.user).order_by("-created_at")

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="tasks_export.csv"'

    writer = csv.writer(response)
    writer.writerow([
        "Title",
        "Status",
        "Priority",
        "Urgency",
        "Importance",
        "Due Date",
        "Estimated Minutes",
        "Tags",
        "Created",
    ])

    for task in tasks:
        created_str = task.created_at.strftime("%Y-%m-%d") if getattr(task, "created_at", None) else ""
        due_str = task.due_date.isoformat() if task.due_date else ""
        writer.writerow([
            task.title,
            task.get_status_display(),
            task.get_priority_display(),
            task.urgency_score,
            task.importance_score,
            due_str,
            task.estimated_minutes or "",
            task.tags,
            created_str,
        ])

    return response