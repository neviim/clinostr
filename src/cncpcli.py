import websocket
import json
import time
import hashlib
import threading
import os
import sys
from datetime import datetime
from colorama import Fore, Style, init

# Inicializar colorama
init(autoreset=True)

try:
    import secp256k1
    SECP256K1_AVAILABLE = True
except ImportError:
    SECP256K1_AVAILABLE = False
    print(f"{Fore.YELLOW}Aviso: Biblioteca secp256k1 não encontrada. Usando implementação alternativa.{Style.RESET_ALL}")

class NostrClientCLI:
    def __init__(self):
        self.private_key = None
        self.public_key = None
        self.ws = None
        self.connected = False
        self.relay_url = "wss://relay.damus.io"
        self.running = True
        
    def generate_keys(self):
        """Gera um novo par de chaves"""
        self.private_key = os.urandom(32)
        self.update_public_key()
        print(f"{Fore.GREEN}✓ Chaves geradas com sucesso!{Style.RESET_ALL}")
        print(f"Chave Privada: {self.private_key.hex()}")
        print(f"Chave Pública: {self.public_key}")
        return self.private_key.hex()
        
    def load_keys(self, private_key_hex):
        """Carrega chaves existentes"""
        try:
            if len(private_key_hex) != 64:
                raise ValueError("Chave privada deve ter 64 caracteres hexadecimais")
            
            self.private_key = bytes.fromhex(private_key_hex)
            self.update_public_key()
            print(f"{Fore.GREEN}✓ Chaves carregadas com sucesso!{Style.RESET_ALL}")
            return True
        except Exception as e:
            print(f"{Fore.RED}✗ Erro ao carregar chaves: {str(e)}{Style.RESET_ALL}")
            return False
            
    def update_public_key(self):
        """Atualiza a chave pública"""
        if self.private_key and SECP256K1_AVAILABLE:
            sk = secp256k1.PrivateKey(self.private_key)
            self.public_key = sk.pubkey.serialize(compressed=True)[1:].hex()
        elif self.private_key:
            # Implementação básica sem secp256k1
            self.public_key = hashlib.sha256(self.private_key).hexdigest()[:64]
            
    def connect_relay(self, relay_url=None):
        """Conecta ao relay Nostr"""
        if relay_url:
            self.relay_url = relay_url
            
        try:
            print(f"{Fore.CYAN}Conectando a {self.relay_url}...{Style.RESET_ALL}")
            
            self.ws = websocket.WebSocketApp(
                self.relay_url,
                on_message=self.on_message,
                on_error=self.on_error,
                on_close=self.on_close
            )
            self.ws.on_open = self.on_open
            
            # Conectar em thread separada
            self.connect_thread = threading.Thread(target=self.ws.run_forever, daemon=True)
            self.connect_thread.start()
            
            # Aguardar conexão
            timeout = 10
            while timeout > 0 and not self.connected:
                time.sleep(0.5)
                timeout -= 0.5
                
            if self.connected:
                print(f"{Fore.GREEN}✓ Conectado com sucesso!{Style.RESET_ALL}")
                return True
            else:
                print(f"{Fore.RED}✗ Tempo esgotado para conexão{Style.RESET_ALL}")
                return False
                
        except Exception as e:
            print(f"{Fore.RED}✗ Erro ao conectar: {str(e)}{Style.RESET_ALL}")
            return False
            
    def on_open(self, ws):
        """Callback quando a conexão é aberta"""
        self.connected = True
        self.subscribe_to_messages()
        
    def on_message(self, ws, message):
        """Callback para mensagens recebidas"""
        try:
            msg = json.loads(message)
            if isinstance(msg, list) and len(msg) > 0 and msg[0] == "EVENT":
                event = msg[1]
                if event.get("kind") == 1:  # Text note
                    timestamp = datetime.fromtimestamp(event["created_at"]).strftime("%H:%M:%S")
                    content = event["content"]
                    pubkey = event["pubkey"][:8] + "..." if len(event["pubkey"]) > 8 else event["pubkey"]
                    
                    print(f"{Fore.BLUE}[{timestamp}]{Style.RESET_ALL} {Fore.YELLOW}{pubkey}:{Style.RESET_ALL} {content}")
        except Exception as e:
            pass  # Ignorar erros de parsing
            
    def on_error(self, ws, error):
        """Callback para erros"""
        print(f"{Fore.RED}Erro WebSocket: {str(error)}{Style.RESET_ALL}")
        
    def on_close(self, ws, close_status_code, close_msg):
        """Callback quando a conexão é fechada"""
        self.connected = False
        print(f"{Fore.YELLOW}Conexão fechada{Style.RESET_ALL}")
        
    def subscribe_to_messages(self):
        """Se inscreve para receber mensagens"""
        if self.connected and self.ws:
            subscription = ["REQ", "sub1", {"kinds": [1], "limit": 50}]
            self.ws.send(json.dumps(subscription))
            
    def send_message(self, content):
        """Envia uma mensagem"""
        if not self.connected:
            print(f"{Fore.RED}✗ Não conectado a nenhum relay!{Style.RESET_ALL}")
            return False
            
        if not self.private_key or not self.public_key:
            print(f"{Fore.RED}✗ Chaves não carregadas!{Style.RESET_ALL}")
            return False
            
        try:
            # Criar evento
            event = {
                "pubkey": self.public_key,
                "created_at": int(time.time()),
                "kind": 1,  # Text note
                "tags": [],
                "content": content
            }
            
            # Assinar evento
            event_id = hashlib.sha256(
                json.dumps([
                    0,
                    event['pubkey'],
                    event['created_at'],
                    event['kind'],
                    event['tags'],
                    event['content']
                ], separators=(',', ':')).encode()
            ).hexdigest()
            
            event['id'] = event_id
            
            # Assinatura
            if SECP256K1_AVAILABLE:
                sk = secp256k1.PrivateKey(self.private_key)
                sig = sk.schnorr_sign(bytes.fromhex(event_id), None, raw=True)
                event['sig'] = sig.hex()
            else:
                # Assinatura mock para demonstração
                event['sig'] = hashlib.sha256((event_id + self.private_key.hex()).encode()).hexdigest()
            
            # Enviar evento
            self.ws.send(json.dumps(["EVENT", event]))
            
            timestamp = datetime.now().strftime("%H:%M:%S")
            pubkey_short = self.public_key[:8] + "..." if len(self.public_key) > 8 else self.public_key
            print(f"{Fore.GREEN}[{timestamp}]{Style.RESET_ALL} {Fore.MAGENTA}{pubkey_short} (você):{Style.RESET_ALL} {content}")
            
            return True
            
        except Exception as e:
            print(f"{Fore.RED}✗ Erro ao enviar mensagem: {str(e)}{Style.RESET_ALL}")
            return False
            
    def disconnect(self):
        """Desconecta do relay"""
        if self.ws:
            self.ws.close()
            self.connected = False
            print(f"{Fore.YELLOW}Desconectado{Style.RESET_ALL}")
            
    def interactive_mode(self):
        """Modo interativo do cliente"""
        print(f"{Fore.CYAN}=== Cliente Nostr CLI ==={Style.RESET_ALL}")
        print(f"{Fore.CYAN}Comandos disponíveis:{Style.RESET_ALL}")
        print("  /help     - Mostrar esta ajuda")
        print("  /connect  - Conectar ao relay")
        print("  /generate - Gerar novas chaves")
        print("  /load     - Carregar chaves existentes")
        print("  /quit     - Sair")
        print("  /disconnect - Desconectar")
        print()
        
        while self.running:
            try:
                message = input(f"{Fore.GREEN}> {Style.RESET_ALL}").strip()
                
                if not message:
                    continue
                    
                if message.startswith("/"):
                    self.handle_command(message)
                else:
                    if self.connected and self.private_key:
                        self.send_message(message)
                    else:
                        print(f"{Fore.RED}✗ Conecte-se e carregue as chaves primeiro!{Style.RESET_ALL}")
                        
            except KeyboardInterrupt:
                print(f"\n{Fore.YELLOW}Saindo...{Style.RESET_ALL}")
                self.running = False
                self.disconnect()
                break
            except EOFError:
                print(f"\n{Fore.YELLOW}Saindo...{Style.RESET_ALL}")
                self.running = False
                self.disconnect()
                break
                
    def handle_command(self, command):
        """Trata comandos do usuário"""
        parts = command.split()
        cmd = parts[0].lower()
        
        if cmd == "/help":
            self.show_help()
        elif cmd == "/connect":
            relay = parts[1] if len(parts) > 1 else None
            self.connect_relay(relay)
        elif cmd == "/generate":
            self.generate_keys()
        elif cmd == "/load":
            if len(parts) > 1:
                self.load_keys(parts[1])
            else:
                print(f"{Fore.RED}Uso: /load <chave_privada_hex>{Style.RESET_ALL}")
        elif cmd == "/disconnect":
            self.disconnect()
        elif cmd == "/quit":
            self.running = False
            self.disconnect()
            print(f"{Fore.CYAN}Até logo!{Style.RESET_ALL}")
        else:
            print(f"{Fore.RED}Comando desconhecido: {cmd}{Style.RESET_ALL}")
            
    def show_help(self):
        """Mostra ajuda"""
        print(f"{Fore.CYAN}=== Ajuda do Cliente Nostr ==={Style.RESET_ALL}")
        print("Comandos:")
        print("  /help                    - Mostrar esta ajuda")
        print("  /connect [relay_url]     - Conectar ao relay")
        print("  /generate               - Gerar novas chaves")
        print("  /load <chave_privada>   - Carregar chaves existentes")
        print("  /disconnect             - Desconectar do relay")
        print("  /quit                   - Sair do cliente")
        print("  <mensagem>              - Enviar mensagem")
        print()

def main():
    """Função principal"""
    client = NostrClientCLI()
    
    # Se argumentos forem passados, usar modo comando
    if len(sys.argv) > 1:
        # Modo comando (para scripts)
        command = sys.argv[1]
        if command == "generate":
            client.generate_keys()
        elif command == "connect" and len(sys.argv) > 2:
            client.connect_relay(sys.argv[2])
        else:
            print("Uso: python run_cli.py [generate|connect <relay_url>]")
    else:
        # Modo interativo
        client.interactive_mode()

if __name__ == "__main__":
    main()