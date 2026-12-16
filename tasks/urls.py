from django.urls import path
from . import views

app_name = 'tasks'

urlpatterns = [
    path('', views.task_list, name='task-list'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('create/', views.create_task, name='create-task'),
    path('smart-create/', views.smart_create_task, name='smart-create'),
    path('detail/<int:pk>/', views.task_detail, name='task-detail'),
    path('edit/<int:pk>/', views.edit_task, name='task-edit'),
    path('delete/<int:pk>/', views.delete_task, name='task-delete'),
    path('toggle/<int:pk>/', views.task_toggle, name='task-toggle'),
    path('score-priority/<int:pk>/', views.score_priority_view, name='task-score-priority'),
    path('decompose/<int:pk>/', views.decompose_task_view, name='task-decompose'),
    path('subtask/toggle/<int:subtask_pk>/', views.toggle_subtask, name='subtask-toggle'),
    path("<int:pk>/subtasks/add/", views.add_subtask, name="add-subtask"),
    path('export/', views.export_csv, name='export-csv'),
]