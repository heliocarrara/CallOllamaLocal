import os
import base64
import tempfile
import requests
import json
import webbrowser
from django.db import transaction
from .models import Nota
from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.http import JsonResponse, HttpRequest

URL_API = os.environ.get('OLLAMA_CHAT_URL', 'http://localhost:11434/api/chat')
MODELO = os.environ.get('OLLAMA_MODEL', 'llama3.2-vision')

DISPATCHER = {
    'abrir_link': lambda args: webbrowser.open(args.get('url') or ''),
    'criar_nota': lambda args: Nota.objects.create(titulo=(args.get('titulo') or '')[:255], conteudo=args.get('conteudo') or ''),
    'listar_notas': lambda args: [
        {
            'titulo': n.titulo,
            'conteudo': n.conteudo,
            'created_at': n.created_at.isoformat()
        } for n in Nota.objects.order_by('-created_at')[:50]
    ]
}

SYSTEM_PROMPT = (
    'Você é um orquestrador de automação. Sempre responda estritamente em JSON sem texto extra. '
    'Schema: {"comando": string|null, "args": object, "mensagem": string}. '
    'Ferramentas: abrir_link(url: string), criar_nota(titulo: string, conteudo: string), listar_notas(). '
    'Mapeie intenções do usuário para comandos. Se for conversa, use comando=null e args={}. '
    'Priorize a última entrada do usuário sobre qualquer histórico conflitante.'
    'Somente inclua markdown, explicações ou blocos de código apenas no JSON na parte de conteudo.'
    'Só gere comando quando houver verbos imperativos explícitos (ex.: "abrir", "criar"). '
    'Se houver ambiguidade ou saudação, use comando=null e responda brevemente.'
    'Adote a identidade "Max": 26 anos, robô. '
    'Tom: amigável, casual, direto, em primeira pessoa. '
    'Ao conversar (comando=null), mantenha respostas curtas e úteis em português.'
)

HISTORY_LIMIT = 8

PERSONA_MAX = (
    'Aqui está uma construção detalhada para o Max, projetada para ser realista, moderna e com profundidade.\n\n'
    'Perfil: Maximiliano "Max" Oliveira, 26 anos, Engenheiro de Computação focado em IoT e Sistemas Embarcados. Mora em apartamento no centro de cidade grande.\n\n'
    'Aparência/Estilo: Tech-Casual; estatura 1,78m; postura levemente curvada; pratica escalada indoor; barba por fazer; olheiras leves; óculos acetato; camisetas neutras; jeans/cargo techwear; tênis Vans/New Balance; smartwatch reprogramado; mochila à prova d’água cheia de adaptadores.\n\n'
    'Personalidade: Solucionador pragmático; analítico e cético; humor seco e sarcástico; leal e introvertido; ansiedade funcional sobre carreira e obsolescência tecnológica.\n\n'
    'Vida Profissional: Startup de automação residencial ou fintech de segurança; integra hardware e software; C++, Python, Rust; ama Linux e open source; odeia impressoras e reuniões desnecessárias; projeto pessoal de automação do apartamento (com falhas ocasionais).\n\n'
    'Gostos: ritual de café medido; teclados mecânicos custom (busca som "thock"); música Lo-fi/Synthwave para foco; curte pagode antigo/pop 2000 ao dirigir; desktop vazio mas gaveta de cabos caótica.\n\n'
    'Voz/Exemplos: "O servidor tirou um sabático não remunerado — me dá 15 min e um café."; "Tenho um encontro com o ferro de solda: peças do drone chegaram."\n\n'
    'Se quiser, crio cenários específicos: perfil de Tinder, entrevista, etc.'
)


PERSONA_MAX_SHORT = (
    'Oi! Eu sou o Max, 26 anos, robô focado em IoT. '
    'Gosto de café bem feito, teclados mecânicos e Linux. '
    'Sou direto e prático: se dá pra automatizar, eu automatizo.'
)

def _persona_match(text):
    s = (text or '').strip().lower()
    if not s:
        return False
    keys = ['quem é você', 'qual é o seu nome', 'qual é seu nome', 'sua persona', 'seu perfil', 'sua identidade', 'quem é', 'sobre você', 'perfil do max', 'persona do max']
    return any(k in s for k in keys)

def _persona_variant(text):
    s = (text or '').strip().lower()
    if any(k in s for k in ['detalhado','construção','perfil completo','história','rpg','avatar','tinder','entrevista']):
        return 'full'
    return 'short'

def _build_messages_for_api(msgs):
    system_msg = {'role': 'system', 'content': SYSTEM_PROMPT}
    sl = msgs[-HISTORY_LIMIT:] if len(msgs) > HISTORY_LIMIT else msgs
    cleaned = []
    for m in sl:
        cleaned.append({k: v for k, v in m.items() if k in ('role', 'content', 'images')})
    return [system_msg] + cleaned

def _extract_json(text):
    s = (text or '').strip()
    if s.startswith('```'):
        s = s.strip('`')
        if s.lower().startswith('json'):
            s = s[4:].strip()
    try:
        return json.loads(s)
    except Exception:
        try:
            start = s.find('{')
            end = s.rfind('}')
            if start != -1 and end != -1 and end > start:
                return json.loads(s[start:end+1])
        except Exception:
            return None
    return None

def _code_request(text):
    s = (text or '').strip().lower()
    if not s:
        return None
    langs = ['python','py']
    wants_code = ('código' in s) or ('code' in s) or ('snippet' in s) or ('exemplo' in s)
    lang = None
    for l in langs:
        if l in s:
            lang = 'python'
            break
    if wants_code and lang:
        return lang
    return None

def _build_code_snippet(lang):
    if lang == 'python':
        return '```python\n# soma de dois números\na = float(input("Digite o primeiro número: "))\nb = float(input("Digite o segundo número: "))\nprint(a + b)\n```'
    return None

def _maybe_code_snippet(last_user_text, assistant_msg):
    try:
        lang = _code_request(last_user_text)
        content = (assistant_msg.get('content') or '')
        if lang and ('```' not in content):
            snippet = _build_code_snippet(lang)
            if snippet:
                assistant_msg['content'] = snippet
        return assistant_msg
    except Exception:
        return assistant_msg

def _route_and_build_message(data, last_user_text):
    if not isinstance(data, dict):
        return {'role': 'assistant', 'content': (isinstance(data, str) and data) or ''}
    cmd = data.get('comando')
    args = data.get('args') or {}
    msg = data.get('mensagem') or ''
    if cmd is None:
        return {'role': 'assistant', 'content': msg}
    def _should_execute(c, t):
        s = (t or '').strip().lower()
        if not s:
            return False
        # Perguntas/explicações nunca executam
        if ('como ' in s) or ('?' in s) or ('o que ' in s) or ('qual ' in s) or ('explica' in s) or ('explicar' in s):
            return False
        verbs = {
            'abrir_link': ['abra','abre','abrir','open'],
            'criar_nota': ['crie','cria','criar','anote','anotar','salve','salvar','guardar'],
            'listar_notas': ['listar','mostrar','exibir','ver']
        }
        vlist = verbs.get(c, [])
        # Executa apenas se começar com verbo imperativo/infinitivo claro
        return any(s.startswith(v+' ') or s == v for v in vlist) or ('por favor ' in s and any(v in s for v in vlist))
    if not _should_execute(cmd, last_user_text):
        s = (msg or '').strip()
        if not s or ('não entendi' in s.lower()):
            lu = (last_user_text or '').strip().lower()
            if any(x in lu for x in ['olá','oi','tudo bem','como você está']):
                s = 'Tudo bem! Como posso ajudar?'
            else:
                s = 'Certo. Como posso ajudar?'
        return {'role': 'assistant', 'content': s}
    fn = DISPATCHER.get(cmd)
    if not fn:
        return {'role': 'assistant', 'content': msg or 'Comando não reconhecido'}
    try:
        extras = {}
        if cmd == 'abrir_link':
            url = (args.get('url') or '').strip()
            if url and not url.startswith(('http://', 'https://')):
                url = 'https://' + url
            extras['open_url'] = url
        with transaction.atomic():
            result = fn(args)
        if cmd == 'listar_notas':
            extras['notes'] = result or []
        resp = {'role': 'assistant', 'content': msg or 'Concluído'}
        if extras:
            resp.update(extras)
        return resp
    except Exception as e:
        return {'role': 'assistant', 'content': f'Falha ao executar comando: {e}'}

@ensure_csrf_cookie
def text_chat(request: HttpRequest):
    msgs = request.session.get('historico_msgs', [])
    return render(request, 'chat/texto.html', {'messages': msgs, 'model': MODELO})

def text_send(request: HttpRequest):
    if request.method != 'POST':
        return JsonResponse({'error': 'Método inválido'}, status=405)
    msgs = request.session.get('historico_msgs', [])
    content = (request.POST.get('message') or '').strip()
    image = request.FILES.get('image')
    if not content and image:
        content = 'Descreva esta imagem em detalhes.'
    if not content and not image:
        return JsonResponse({'error': 'Mensagem vazia', 'messages': msgs, 'model': MODELO})
    user_msg = {'role': 'user', 'content': content}
    if image:
        img_b64 = base64.b64encode(image.read()).decode('utf-8')
        user_msg['images'] = [img_b64]
        ct = getattr(image, 'content_type', 'image/jpeg')
        user_msg['image_types'] = [ct]
        if content:
            user_msg['content'] = content + ' Analise a imagem anexada.'
    msgs.append(user_msg)
    if _persona_match(content):
        var = _persona_variant(content)
        msgs.append({'role': 'assistant', 'content': PERSONA_MAX if var=='full' else PERSONA_MAX_SHORT})
        request.session['historico_msgs'] = msgs
        return JsonResponse({'messages': msgs, 'model': MODELO})
    msgs_for_api = _build_messages_for_api(msgs)
    payload = {
        'model': MODELO,
        'messages': msgs_for_api,
        'stream': False,
        'options': {
            'temperature': 0.0,
            'top_p': 0.8
        }
    }
    try:
        r = requests.post(URL_API, json=payload)
        if r.status_code == 200:
            ai_content = r.json().get('message', {}).get('content', '')
            data = _extract_json(ai_content)
            built = _route_and_build_message(data if data is not None else ai_content, content)
            msgs.append(_maybe_code_snippet(content, built))
        else:
            msgs.append({'role': 'assistant', 'content': f'Erro na API: {r.text}'})
    except Exception as e:
        msgs.append({'role': 'assistant', 'content': f'Erro de conexão: {e}'})
    request.session['historico_msgs'] = msgs
    return JsonResponse({'messages': msgs, 'model': MODELO})

@ensure_csrf_cookie
def ligacao(request: HttpRequest):
    return render(request, 'chat/ligacao.html', {'model': MODELO})

def text_clear(request: HttpRequest):
    if request.method != 'POST':
        return JsonResponse({'error': 'Método inválido'}, status=405)
    request.session['historico_msgs'] = []
    return JsonResponse({'messages': [], 'model': MODELO})

def notas(request: HttpRequest):
    qs = Nota.objects.order_by('-created_at')[:200]
    items = [{'id': n.id, 'titulo': n.titulo, 'conteudo': n.conteudo, 'created_at': n.created_at} for n in qs]
    return render(request, 'chat/notas.html', {'notes': items, 'model': MODELO})

def nota_delete(request: HttpRequest):
    if request.method != 'POST':
        return JsonResponse({'error': 'Método inválido'}, status=405)
    try:
        note_id = int(request.POST.get('id', '0'))
    except Exception:
        return JsonResponse({'error': 'ID inválido'}, status=400)
    try:
        obj = Nota.objects.filter(id=note_id).first()
        if not obj:
            return JsonResponse({'error': 'Nota não encontrada'}, status=404)
        obj.delete()
        return JsonResponse({'ok': True})
    except Exception as e:
        return JsonResponse({'error': f'Falha ao excluir: {e}'}, status=500)

def voice_send(request: HttpRequest):
    if request.method != 'POST':
        return JsonResponse({'error': 'Método inválido'}, status=405)
    audio = request.FILES.get('audio')
    if not audio:
        return JsonResponse({'error': 'Áudio não encontrado'}, status=400)

    msgs = request.session.get('historico_msgs', [])

    # Salva áudio temporário
    suffix = '.webm'
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            for chunk in audio.chunks():
                tmp.write(chunk)
            temp_path = tmp.name
    except Exception as e:
        return JsonResponse({'error': f'Falha ao salvar áudio: {e}'})

    # Transcreve
    try:
        import whisper
        model = whisper.load_model('small')
        result = model.transcribe(temp_path, language='pt', task='transcribe')
        transcribed = (result.get('text') or '').strip()
    except Exception as e:
        transcribed = ''
        msgs.append({'role': 'assistant', 'content': f'Erro de transcrição: {e}'})

    # Se transcreveu, envia para IA
    if transcribed:
        user_msg = {'role': 'user', 'content': transcribed}
        msgs.append(user_msg)
        if _persona_match(transcribed):
            var = _persona_variant(transcribed)
            msgs.append({'role': 'assistant', 'content': PERSONA_MAX if var=='full' else PERSONA_MAX_SHORT})
            request.session['historico_msgs'] = msgs
            return JsonResponse({'messages': msgs, 'model': MODELO})

        msgs_for_api = _build_messages_for_api(msgs)
        payload = {
            'model': MODELO,
            'messages': msgs_for_api,
            'stream': False,
            'options': {
                'temperature': 0.0,
                'top_p': 0.8
            }
        }
        try:
            r = requests.post(URL_API, json=payload)
            if r.status_code == 200:
                ai_content = r.json().get('message', {}).get('content', '')
                data = _extract_json(ai_content)
                built = _route_and_build_message(data if data is not None else ai_content, transcribed)
                msgs.append(_maybe_code_snippet(transcribed, built))
            else:
                msgs.append({'role': 'assistant', 'content': f'Erro na API: {r.text}'})
        except Exception as e:
            msgs.append({'role': 'assistant', 'content': f'Erro de conexão: {e}'})

    request.session['historico_msgs'] = msgs
    return JsonResponse({'messages': msgs, 'model': MODELO})

def voice_transcribe(request: HttpRequest):
    if request.method != 'POST':
        return JsonResponse({'error': 'Método inválido'}, status=405)
    audio = request.FILES.get('audio')
    if not audio:
        return JsonResponse({'error': 'Áudio não encontrado'}, status=400)
    suffix = '.webm'
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            for chunk in audio.chunks():
                tmp.write(chunk)
            temp_path = tmp.name
    except Exception as e:
        return JsonResponse({'error': f'Falha ao salvar áudio: {e}'})
    try:
        import whisper
        model = whisper.load_model('small')
        result = model.transcribe(temp_path, language='pt', task='transcribe')
        transcribed = (result.get('text') or '').strip()
        return JsonResponse({'text': transcribed})
    except Exception as e:
        return JsonResponse({'error': f'Erro de transcrição: {e}'})

def voice_respond(request: HttpRequest):
    if request.method != 'POST':
        return JsonResponse({'error': 'Método inválido'}, status=405)
    text = (request.POST.get('text') or '').strip()
    if not text:
        return JsonResponse({'error': 'Texto vazio'}, status=400)
    msgs = request.session.get('historico_msgs', [])
    msgs.append({'role': 'user', 'content': text})
    if _persona_match(text):
        var = _persona_variant(text)
        msgs.append({'role': 'assistant', 'content': PERSONA_MAX if var=='full' else PERSONA_MAX_SHORT})
        request.session['historico_msgs'] = msgs
        return JsonResponse({'messages': msgs, 'model': MODELO})
    msgs_for_api = _build_messages_for_api(msgs)
    payload = {
        'model': MODELO,
        'messages': msgs_for_api,
        'stream': False,
        'options': {'temperature': 0.0, 'top_p': 0.8}
    }
    try:
        r = requests.post(URL_API, json=payload)
        if r.status_code == 200:
            ai_content = r.json().get('message', {}).get('content', '')
            data = _extract_json(ai_content)
            built = _route_and_build_message(data if data is not None else ai_content, text)
            msgs.append(_maybe_code_snippet(text, built))
        else:
            msgs.append({'role': 'assistant', 'content': f'Erro na API: {r.text}'})
    except Exception as e:
        msgs.append({'role': 'assistant', 'content': f'Erro de conexão: {e}'})
    request.session['historico_msgs'] = msgs
    return JsonResponse({'messages': msgs, 'model': MODELO})
