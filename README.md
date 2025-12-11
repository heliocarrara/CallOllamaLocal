# OllamaLocal — Como rodar

## Sobre o Projeto
- Aplicação web local com chat de texto e voz integrada ao Ollama (modelo `llama3.2-vision`) e transcrição com Whisper.
- Conversa natural com persona "Max" e pequenas automações (abrir links, criar/listar notas).
- UX de voz otimizada: VAD ajustado para evitar cortes por cliques, captura com `autoGainControl`, `noiseSuppression`, `sampleRate=16000` e sem `echoCancellation`.

### Principais Funcionalidades
- Chat de texto com suporte opcional a imagem e respostas do modelo via Ollama.
- Ligação (voz) no navegador: capta fala, transcreve com Whisper e responde, com TTS no browser.
- Automação simples por intenção: abrir link, criar nota, listar notas.
- Fallback de código: se o modelo não retornar snippet, o backend insere um exemplo básico (Python).

### Arquitetura Resumida
- Backend (Django): endpoints para texto/voz/notas; integração com Ollama (`requests`) e Whisper local.
- Frontend (HTML/JS): `getUserMedia` + `MediaRecorder`, análise de áudio com `AudioContext` para VAD, TTS com `speechSynthesis`.
- Banco: SQLite padrão via migrações.


## Requisitos
- Python 3.10+ (Windows/macOS/Linux)
- Pip e virtualenv (recomendado)
- FFmpeg instalado no sistema (necessário para transcrição com Whisper)
- Ollama instalado e rodando localmente

## Dependências Python
Instale as bibliotecas necessárias no ambiente virtual:

```bash
python -m venv .venv
.venv\Scripts\activate  # Windows
# source .venv/bin/activate  # macOS/Linux
pip install -U pip
pip install django requests openai-whisper
```

Observação: o pacote Whisper no PyPI é `openai-whisper`. Em algumas máquinas pode ser necessário instalar FFmpeg separadamente:

```bash
# Windows: baixe em https://ffmpeg.org/ e adicione ffmpeg ao PATH
# macOS (Homebrew): brew install ffmpeg
# Linux (Debian/Ubuntu): sudo apt-get install ffmpeg
```

## Configuração do Ollama
Certifique-se de que o Ollama está ativo e que o modelo está disponível.

```bash
ollama serve
ollama run llama3.2-vision  # baixa o modelo, se necessário
```

Por padrão, o backend usa `http://localhost:11434/api/chat` e o modelo `llama3.2-vision`. Você pode alterar via variáveis de ambiente:

```bash
set OLLAMA_CHAT_URL=http://localhost:11434/api/chat   # Windows
set OLLAMA_MODEL=llama3.2-vision
# export OLLAMA_CHAT_URL=...  # macOS/Linux
# export OLLAMA_MODEL=...
```

## Inicialização do banco de dados
Execute as migrações do Django (SQLite padrão):

```bash
python chatweb\manage.py migrate
```

## Executando o servidor web (Django)

```bash
python chatweb\manage.py runserver 127.0.0.1:8000
```

Acesse em `http://127.0.0.1:8000/`.

## Páginas principais
- Chat de texto: `http://127.0.0.1:8000/chat/texto/`
  <img width="1276" height="842" alt="image" src="https://github.com/user-attachments/assets/58577c22-ca55-4571-b6dd-265327516703" />

- Ligação (voz): `http://127.0.0.1:8000/chat/ligacao/`
 ![Gravando-2025-12-11-185551](https://github.com/user-attachments/assets/e999bcfd-c605-479e-b87f-62fc44b043f5)



- Notas: `http://127.0.0.1:8000/chat/notas/`
  <img width="1274" height="610" alt="image" src="https://github.com/user-attachments/assets/9905bb1f-44f1-48a5-b699-785132abba26" />


## Voz e transcrição
- Use Chrome ou Edge (suporte a `MediaRecorder` e `getUserMedia`).
- Permita acesso ao microfone quando solicitado.
- A captura usa `audio/webm` com Opus; o backend transcreve com Whisper.
- Ajustes de qualidade já aplicados: `autoGainControl`, `noiseSuppression`, `sampleRate=16000`, `echoCancellation=false` e VAD menos sensível a cliques.

## Troubleshooting
- Erro de transcrição: verifique se o FFmpeg está instalado e no PATH.
- API do Ollama indisponível: confirme `ollama serve` e o modelo configurado.
- Microfone não funciona: teste em Chrome/Edge e verifique permissões do site.
- Variáveis de ambiente no Windows: use `set NOME=valor` na mesma sessão do terminal antes de iniciar o servidor.
