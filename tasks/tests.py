from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Subtask, Task

User = get_user_model()


class TaskOwnershipTests(TestCase):
    """Ensure users can only view, modify, toggle, decompose, or delete their own tasks."""

    def setUp(self):
        self.owner = User.objects.create_user(username="alice", password="password123")
        self.other_user = User.objects.create_user(username="bob", password="password123")

        self.task = Task.objects.create(
            user=self.owner,
            title="Alice Confidential Roadmap",
            description="Q4 strategic priorities",
            priority="high",
            urgency_score=8,
            importance_score=8,
        )
        self.subtask = Subtask.objects.create(
            task=self.task,
            title="Draft executive summary",
            order=1,
        )

    def test_unauthenticated_user_redirected_to_login(self):
        response = self.client.get(reverse("tasks:task-list"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("tasks:login"), response.url)

    def test_other_user_cannot_see_task_on_dashboard(self):
        self.client.login(username="bob", password="password123")
        response = self.client.get(reverse("tasks:task-list"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Alice Confidential Roadmap")

    def test_other_user_gets_404_on_detail_edit_delete_toggle_and_ai_actions(self):
        self.client.login(username="bob", password="password123")

        # Read-only detail
        res_detail = self.client.get(reverse("tasks:task-detail", args=[self.task.pk]))
        self.assertEqual(res_detail.status_code, 404)

        # Edit
        res_edit = self.client.post(
            reverse("tasks:task-edit", args=[self.task.pk]),
            {"title": "Hacked Title"},
        )
        self.assertEqual(res_edit.status_code, 404)

        # Toggle
        res_toggle = self.client.post(reverse("tasks:task-toggle", args=[self.task.pk]))
        self.assertEqual(res_toggle.status_code, 404)

        # Decompose
        res_decompose = self.client.post(reverse("tasks:task-decompose", args=[self.task.pk]))
        self.assertEqual(res_decompose.status_code, 404)

        # Score priority
        res_score = self.client.post(reverse("tasks:task-score-priority", args=[self.task.pk]))
        self.assertEqual(res_score.status_code, 404)

        # Add manual subtask
        res_add_subtask = self.client.post(
            reverse("tasks:add-subtask", args=[self.task.pk]),
            {"title": "Injected subtask"},
        )
        self.assertEqual(res_add_subtask.status_code, 404)
        self.assertFalse(self.task.subtasks.filter(title="Injected subtask").exists())

        # Subtask toggle
        res_subtask = self.client.post(reverse("tasks:subtask-toggle", args=[self.subtask.pk]))
        self.assertEqual(res_subtask.status_code, 404)

        # Delete
        res_delete = self.client.post(reverse("tasks:task-delete", args=[self.task.pk]))
        self.assertEqual(res_delete.status_code, 404)

        # Confirm task still exists unchanged
        self.task.refresh_from_db()
        self.assertEqual(self.task.title, "Alice Confidential Roadmap")


class SmartTaskCreationTests(TestCase):
    """Test natural-language task parsing and creation."""

    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="password123")
        self.client.login(username="alice", password="password123")

    @patch("tasks.views.score_task_priority")
    @patch("tasks.views.parse_smart_task")
    def test_smart_create_parses_structured_fields_and_scores_priority(
        self, mock_parse, mock_score
    ):
        tomorrow = timezone.localdate() + timedelta(days=1)
        mock_parse.return_value = {
            "title": "Submit Q4 financial report",
            "description": "Include revenue breakdown and forecast",
            "due_date": tomorrow,
            "estimated_minutes": 90,
            "tags": ["finance", "q4"],
        }
        mock_score.return_value = {
            "urgency_score": 9,
            "importance_score": 8,
            "priority": "urgent",
        }

        response = self.client.post(
            reverse("tasks:smart-create"),
            {"smart_input": "Submit Q4 financial report by tomorrow, 90m #finance #q4"},
        )

        created = Task.objects.get(user=self.user)
        self.assertRedirects(response, reverse("tasks:task-detail", args=[created.pk]))
        self.assertEqual(created.title, "Submit Q4 financial report")
        self.assertEqual(created.due_date, tomorrow)
        self.assertEqual(created.estimated_minutes, 90)
        self.assertEqual(created.tags, "finance, q4")
        self.assertEqual(created.priority, "urgent")
        self.assertEqual(created.urgency_score, 9)
        self.assertEqual(created.importance_score, 8)

    def test_smart_create_rejects_empty_input(self):
        response = self.client.post(reverse("tasks:smart-create"), {"smart_input": "   "})
        self.assertRedirects(response, reverse("tasks:task-list"))
        self.assertEqual(Task.objects.count(), 0)


class PriorityScoringTests(TestCase):
    """Test priority derivation logic and re-scoring view."""

    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="password123")
        self.client.login(username="alice", password="password123")
        self.task = Task.objects.create(
            user=self.user,
            title="Fix production auth outage",
            priority="low",
            urgency_score=2,
            importance_score=2,
        )

    def test_derive_priority_thresholds(self):
        self.assertEqual(Task.derive_priority(9, 9), "urgent")
        self.assertEqual(Task.derive_priority(8, 6), "high")
        self.assertEqual(Task.derive_priority(5, 5), "medium")
        self.assertEqual(Task.derive_priority(2, 3), "low")

    @patch("tasks.views.score_task_priority")
    def test_score_priority_view_updates_task(self, mock_score):
        mock_score.return_value = {
            "urgency_score": 10,
            "importance_score": 9,
            "priority": "urgent",
        }

        response = self.client.post(reverse("tasks:task-score-priority", args=[self.task.pk]))
        self.assertRedirects(response, reverse("tasks:task-detail", args=[self.task.pk]))

        self.task.refresh_from_db()
        self.assertEqual(self.task.urgency_score, 10)
        self.assertEqual(self.task.importance_score, 9)
        self.assertEqual(self.task.priority, "urgent")


class TaskDecompositionTests(TestCase):
    """Test AI task decomposition and subtask toggling."""

    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="password123")
        self.client.login(username="alice", password="password123")
        self.task = Task.objects.create(
            user=self.user,
            title="Launch marketing landing page",
            description="Hero section, pricing table, and analytics",
        )

    @patch("tasks.views.decompose_task")
    def test_decompose_creates_subtasks_in_order(self, mock_decompose):
        mock_decompose.return_value = [
            "Write hero copy and CTA",
            "Design responsive pricing table",
            "Configure conversion tracking",
            "Run cross-browser QA",
        ]

        response = self.client.post(reverse("tasks:task-decompose", args=[self.task.pk]))
        self.assertRedirects(response, reverse("tasks:task-detail", args=[self.task.pk]))

        subtasks = list(self.task.subtasks.all())
        self.assertEqual(len(subtasks), 4)
        self.assertEqual([s.title for s in subtasks], mock_decompose.return_value)
        self.assertEqual([s.order for s in subtasks], [1, 2, 3, 4])

    def test_toggle_subtask_flips_completion(self):
        subtask = Subtask.objects.create(task=self.task, title="Step 1", is_completed=False)
        response = self.client.post(reverse("tasks:subtask-toggle", args=[subtask.pk]))
        self.assertRedirects(response, reverse("tasks:task-detail", args=[self.task.pk]))

        subtask.refresh_from_db()
        self.assertTrue(subtask.is_completed)


class ManualSubtaskCreationTests(TestCase):
    """Test manually adding custom subtasks to a user's own task."""

    def setUp(self):
        self.owner = User.objects.create_user(username="alice", password="password123")
        self.other_user = User.objects.create_user(username="bob", password="password123")
        self.task = Task.objects.create(
            user=self.owner,
            title="Ship release v1.0",
        )
        Subtask.objects.create(
            task=self.task,
            title="Existing step",
            order=1,
        )

    def test_unauthenticated_user_redirected_when_adding_subtask(self):
        response = self.client.post(
            reverse("tasks:add-subtask", args=[self.task.pk]),
            {"title": "Unauthorized step"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("tasks:login"), response.url)
        self.assertEqual(self.task.subtasks.count(), 1)

    def test_owner_can_add_custom_subtask_with_next_order(self):
        self.client.login(username="alice", password="password123")
        response = self.client.post(
            reverse("tasks:add-subtask", args=[self.task.pk]),
            {"title": "  Verify production smoke tests  "},
        )
        self.assertRedirects(response, reverse("tasks:task-detail", args=[self.task.pk]))

        subtask = self.task.subtasks.get(title="Verify production smoke tests")
        self.assertEqual(subtask.order, 2)
        self.assertFalse(subtask.is_completed)

    def test_blank_subtask_title_does_not_create_subtask(self):
        self.client.login(username="alice", password="password123")
        response = self.client.post(
            reverse("tasks:add-subtask", args=[self.task.pk]),
            {"title": "   "},
        )
        self.assertRedirects(response, reverse("tasks:task-detail", args=[self.task.pk]))
        self.assertEqual(self.task.subtasks.count(), 1)

    def test_other_user_cannot_add_subtask_to_another_users_task(self):
        self.client.login(username="bob", password="password123")
        response = self.client.post(
            reverse("tasks:add-subtask", args=[self.task.pk]),
            {"title": "Bob's subtask"},
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.task.subtasks.count(), 1)


class SemanticSearchAndHtmxTests(TestCase):
    """Test semantic search filtering and HTMX out-of-band status toggles."""

    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="password123")
        self.client.login(username="alice", password="password123")

        self.t1 = Task.objects.create(
            user=self.user,
            title="Morning gym session",
            description="30 minutes cardio and strength training",
            tags="health, fitness",
        )
        self.t2 = Task.objects.create(
            user=self.user,
            title="Prepare tax documents",
            description="Gather W-2 and deductions",
            tags="finance",
        )

    @patch("tasks.views.semantic_search_tasks")
    def test_semantic_search_uses_ai_matcher_when_enabled(self, mock_semantic):
        mock_semantic.return_value = [self.t1]

        response = self.client.get(
            reverse("tasks:task-list"),
            {"q": "workout routine", "semantic": "1"},
        )
        self.assertEqual(response.status_code, 200)
        mock_semantic.assert_called_once()
        self.assertContains(response, "Morning gym session")
        self.assertNotContains(response, "Prepare tax documents")

    def test_htmx_toggle_returns_card_and_oob_stats(self):
        response = self.client.post(
            reverse("tasks:task-toggle", args=[self.t1.pk]),
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(response.status_code, 200)
        self.t1.refresh_from_db()
        self.assertEqual(self.t1.status, "completed")
        self.assertContains(response, f'id="task-card-{self.t1.pk}"')
        self.assertContains(response, 'id="stats-bar" hx-swap-oob="true"')