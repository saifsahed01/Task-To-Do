from django.conf import settings
from django.db import models
from django.utils import timezone


class Task(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('completed', 'Completed'),
    ]

    PRIORITY_CHOICES = [
        ('low', 'Low'),
        ('medium', 'Medium'),
        ('high', 'High'),
        ('urgent', 'Urgent'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='tasks',
    )
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')

    # Core + AI-Enhanced Fields
    priority = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default='medium')
    urgency_score = models.PositiveSmallIntegerField(default=5)      # 1-10
    importance_score = models.PositiveSmallIntegerField(default=5)   # 1-10
    due_date = models.DateField(null=True, blank=True)
    estimated_minutes = models.PositiveIntegerField(null=True, blank=True)
    tags = models.CharField(max_length=255, blank=True, default='')  # Comma-separated tags

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title

    @property
    def is_overdue(self):
        if self.due_date and self.status != 'completed':
            return self.due_date < timezone.localdate()
        return False

    @property
    def tag_list(self):
        if not self.tags:
            return []
        return [tag.strip() for tag in self.tags.split(',') if tag.strip()]

    @property
    def priority_weight(self):
        weights = {'urgent': 4, 'high': 3, 'medium': 2, 'low': 1}
        return weights.get(self.priority, 2)

    @classmethod
    def derive_priority(cls, urgency: int, importance: int) -> str:
        avg = (urgency + importance) / 2
        if urgency >= 8 and importance >= 8:
            return 'urgent'
        if avg >= 7 or urgency >= 8 or importance >= 8:
            return 'high'
        if avg >= 4:
            return 'medium'
        return 'low'


class Subtask(models.Model):
    task = models.ForeignKey(
        Task,
        on_delete=models.CASCADE,
        related_name='subtasks',
    )
    title = models.CharField(max_length=255)
    is_completed = models.BooleanField(default=False)
    order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return self.title