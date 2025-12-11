from django.db import models

class Nota(models.Model):
    titulo = models.CharField(max_length=255)
    conteudo = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.titulo
