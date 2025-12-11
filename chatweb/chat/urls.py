from django.urls import path
from . import views

urlpatterns = [
    path('', views.text_chat, name='index'),
    path('chat/texto/', views.text_chat, name='text_chat'),
    path('chat/send/', views.text_send, name='text_send'),
    path('chat/ligacao/', views.ligacao, name='ligacao'),
    path('chat/clear/', views.text_clear, name='text_clear'),
    path('chat/voice_send/', views.voice_send, name='voice_send'),
    path('chat/voice_transcribe/', views.voice_transcribe, name='voice_transcribe'),
    path('chat/voice_respond/', views.voice_respond, name='voice_respond'),
    path('chat/notas/', views.notas, name='notas'),
    path('chat/notas/delete/', views.nota_delete, name='nota_delete'),
]
