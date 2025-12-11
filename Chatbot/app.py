import requests
import base64
import whisper
import os
import sys

# --- CONFIGURAÇÕES ---
# Conecta no Ollama rodando no seu PC
URL_API = "http://localhost:11434/api/chat"
# Modelo 11B (Ideal para sua RTX 16GB - Consome ~8GB VRAM)
MODELO = "llama3.2-vision" 

# Memória do Chat
historico_msgs = []

def codificar_imagem(caminho_imagem):
    """Transforma o arquivo de imagem em código para a IA ler"""
    if not os.path.exists(caminho_imagem):
        print(f"❌ Erro: Imagem '{caminho_imagem}' não encontrada.")
        return None
    with open(caminho_imagem, "rb") as image_file:
        return base64.b64encode(image_file.read()).decode('utf-8')

def transcrever_audio(caminho_audio):
    """Usa o Whisper para ouvir o áudio e transformar em texto"""
    if not os.path.exists(caminho_audio):
        print(f"❌ Erro: Áudio '{caminho_audio}' não encontrado.")
        return None
    
    print("🎧 Processando áudio (Isso roda na CPU/RAM)...")
    # 'small' é um bom equilíbrio. Se quiser mais precisão, use 'medium'
    model = whisper.load_model("small") 
    result = model.transcribe(caminho_audio)
    return result["text"]

def enviar_mensagem(texto, caminho_imagem=None):
    global historico_msgs

    # Monta a mensagem do usuário
    mensagem = {"role": "user", "content": texto}

    # Se tiver imagem, anexa
    if caminho_imagem:
        img_b64 = codificar_imagem(caminho_imagem)
        if img_b64:
            mensagem["images"] = [img_b64]
            print(f"📎 Imagem '{caminho_imagem}' anexada.")

    # Adiciona ao histórico
    historico_msgs.append(mensagem)

    # Prepara o envio
    payload = {
        "model": MODELO,
        "messages": historico_msgs,
        "stream": False
    }

    print(f"🤖 Llama ({MODELO}) está pensando...")
    
    try:
        response = requests.post(URL_API, json=payload)
        
        if response.status_code == 200:
            resposta_ia = response.json()['message']['content']
            
            # Adiciona resposta da IA ao histórico
            historico_msgs.append({"role": "assistant", "content": resposta_ia})
            return resposta_ia
        else:
            return f"Erro na API: {response.text}"
            
    except Exception as e:
        return f"Erro de conexão (Ollama está rodando?): {e}"

# --- LOOP PRINCIPAL ---
if __name__ == "__main__":
    prompt_once = os.environ.get("PROMPT_ONCE")
    if prompt_once:
        resposta = enviar_mensagem(prompt_once)
        print(resposta)
        sys.exit(0)

    print("="*40)
    print(f"⚡ CHATBOT LOCAL INICIADO - MODELO: {MODELO}")
    print("Dica: Para enviar imagem, digite: img:nomedafoto.jpg")
    print("Dica: Para enviar áudio, digite: audio:gravação.mp3")
    print("="*40)

    while True:
        entrada = input("\n👤 Você: ").strip()

        if entrada.lower() in ['sair', 'exit']:
            break
        
        texto_final = entrada
        imagem_path = None

        if entrada.startswith("audio:"):
            caminho_audio = entrada.replace("audio:", "").strip()
            texto_transcrito = transcrever_audio(caminho_audio)
            if texto_transcrito:
                print(f"🗣️ Áudio transcrito: {texto_transcrito}")
                texto_final = texto_transcrito
            else:
                continue

        elif entrada.startswith("img:"):
            partes = entrada.split(" ", 1)
            imagem_path = partes[0].replace("img:", "")
            if len(partes) > 1:
                texto_final = partes[1]
            else:
                texto_final = "Descreva esta imagem em detalhes."

        if texto_final:
            resposta = enviar_mensagem(texto_final, imagem_path)
            print(f"\n🤖 Bot: {resposta}")
