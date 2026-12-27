# PS4 Cheat MCP

Servidor [MCP](https://modelcontextprotocol.io) open source que permite a uma IA, como o Claude, analisar a
memória dos seus jogos de PS4 e criar cheats com você, em linguagem natural. Funciona com um console
desbloqueado que esteja rodando o `ps4debug`.

> *English: an open source MCP server that lets an AI assistant scan, read, patch and disassemble PS4 game memory
> through ps4debug, and save cheats as GoldHEN-compatible JSON. For offline use on your own console.*

**Use só em jogos seus e offline.** Não use em partidas online: prejudica outros jogadores e pode banir sua conta.

## O que dá para fazer
- Achar valores como vida, dinheiro ou munição, mesmo sem saber o número exato
- Alterar, congelar e desfazer valores
- Desmontar e pesquisar o código do jogo
- Descobrir qual instrução altera um valor, com o debugger
- Salvar cheats em JSON, no formato usado pelo menu do GoldHEN

## Estado do projeto
Versão inicial (0.1.0), testada em **um** console, com `ps4debug` 1.3 e um jogo.

| Parte | Situação |
|---|---|
| Conexão, leitura, busca de valores e padrões, disassembly | Testado em console real |
| Escrita e ativação de cheats | Testado em console real |
| Cheat em JSON no menu do GoldHEN | Testado em console real |
| Congelar, desfazer, ponteiros, assinaturas e code caves | Testado só no PS4 simulado |
| **Debugger** (`debug_attach`, `find_what_accesses`) | Testado só no PS4 simulado |
| Android (Termux, sem root) | Testado em console real, exceto o debugger, que não funciona sem root |
| PS5 | Não testado |

## Requisitos
- PS4 desbloqueado, com o `ps4debug` carregado e na mesma rede do PC ou celular
- No PC, [uv](https://docs.astral.sh/uv/), que baixa o Python e as dependências
- No Android, [Termux](https://termux.dev); veja [Android](#android-termux-sem-root)
- Um cliente MCP, como o [Claude Code](https://claude.com/claude-code)

Testado no Windows 11 e no Android, pelo Termux. Deve funcionar em Linux e macOS, mas isso não foi testado. No Linux, o
debugger pode exigir permissão extra, porque usa a porta 755.

## Instalação
```
git clone https://github.com/LeonardoLimaMH/PS4-CHEAT-MCP
cd PS4-CHEAT-MCP
uv sync --no-dev
claude
```
O Claude Code encontra o `.mcp.json` da pasta e pede para aprovar o servidor `ps4`.

Para usar a partir de qualquer pasta:
```
claude mcp add ps4 --scope user -- uv run --no-dev --directory CAMINHO/PS4-CHEAT-MCP ps4-cheat-mcp
```

Em outros clientes MCP:
```json
{
  "mcpServers": {
    "ps4": {
      "command": "uv",
      "args": ["run", "--no-dev", "--directory", "CAMINHO/PS4-CHEAT-MCP", "ps4-cheat-mcp"]
    }
  }
}
```

### Android (Termux, sem root)
Testado no Android com Python 3.14. Conexão, busca, leitura, escrita e cheats funcionam. **O debugger
(`debug_attach`, `find_what_accesses`) não funciona sem root**, porque o Android reserva as portas abaixo de 1024 e
o `ps4debug` usa a 755.

Não use `uv sync` nem o `.mcp.json` da pasta: algumas dependências não têm binário para Android. Use os pacotes do
Termux e compile só o `pydantic-core`. Deixe o ambiente fora de `/storage`, que não aceita links.

1. Instale os pacotes e crie o ambiente:
   ```
   pkg update
   pkg install git python python-numpy python-rpds-py python-cryptography rust maturin
   git clone https://github.com/LeonardoLimaMH/PS4-CHEAT-MCP ~/PS4-CHEAT-MCP
   python -m venv --system-site-packages ~/ps4mcp-venv
   ~/ps4mcp-venv/bin/pip install "capstone>=5,<6"
   ```
2. Baixe do [PyPI](https://pypi.org/project/pydantic-core/#files) o código-fonte (`.tar.gz`) do `pydantic-core`, na
   versão exigida pelo `pydantic` atual (2.50.5 para o 2.14.4). Extraia dentro da pasta do Termux e, na pasta
   extraída, compile (cerca de 2 minutos):
   ```
   export ANDROID_API_LEVEL=24 CARGO_PROFILE_RELEASE_LTO=off CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16 CARGO_PROFILE_RELEASE_OPT_LEVEL=1
   maturin build --release -i ~/ps4mcp-venv/bin/python -o ~/wheels
   ~/ps4mcp-venv/bin/pip install ~/wheels/pydantic_core-*.whl
   ~/ps4mcp-venv/bin/pip install --only-binary=:all: "mcp>=2.4,<3"
   ```
3. Registre o servidor:
   ```
   claude mcp add ps4 --scope user -e PYTHONPATH=$HOME/PS4-CHEAT-MCP/src -e PS4_MCP_CHEATS=$HOME/PS4-CHEAT-MCP/cheats -- ~/ps4mcp-venv/bin/python -m ps4_cheat_mcp.server
   ```

No Android, as buscas usam 1 conexão em vez de 3: ficam mais lentas, mas exigem menos do console. Para mudar, use
`PS4_MCP_CONNECTIONS`.

## Primeiro cheat
Abra o jogo offline, **salve** e peça:

> Conecte no PS4 em 192.168.x.x e me ajude a criar um cheat de dinheiro infinito. Tenho 1500 agora.

O caminho costuma ser este:
1. A IA procura o valor que você vê na tela.
2. Você gasta ou ganha um pouco e diz o novo número. Repita até sobrarem poucos endereços.
3. Ela altera o valor, com a sua permissão, e você confere no jogo.
4. Para um cheat permanente, ela procura o código responsável, porque os endereços de dados mudam.
5. `save_cheat` grava o resultado em um arquivo.

### Dicas
- Comece com um número grande e incomum: 1500 é muito mais fácil de achar que 2.
- Pause o jogo durante a busca e evite trocar de área entre um filtro e outro.
- Tente primeiro com `max_region_kb` em 256, que ignora regiões grandes e lê bem menos memória.
- A tela pode demorar a mostrar o valor novo. Teste usando o item.
- Use cabo de rede. Medimos de 3 a 7 MB/s com o console no Wi-Fi e cerca de 31 MB/s com ele no cabo.

## Ferramentas
| Ferramenta | O que faz |
|---|---|
| `find_console` | Procura o PS4 na rede local |
| `connect` | Conecta ao `ps4debug` |
| `select_game` | Seleciona o jogo aberto; repita quando ele reabrir |
| `memory_map` | Lista as regiões de memória |
| `read_memory` | Lê valores ou bytes |
| `write_memory` ⚠️ | Altera valores ou código |
| `undo_write` ⚠️ | Restaura os bytes anteriores |
| `freeze_value` / `unfreeze` ⚠️ | Mantém um valor fixo, enquanto o servidor estiver aberto |
| `scan_start` / `scan_next` | Inicia e filtra uma busca |
| `scan_status` / `scan_cancel` | Acompanha ou cancela a busca |
| `find_pattern` | Procura bytes, com `??` como curinga |
| `find_pointers` | Acha ponteiros para um endereço |
| `disassemble` | Mostra o código em assembly |
| `disassemble_bytes` | Confere um patch antes de gravar, sem usar o console |
| `find_code_references` | Acha o código que usa um endereço fixo |
| `make_signature` | Cria um padrão para reencontrar um trecho de código |
| `find_code_cave` | Acha espaço vazio para código extra |
| `debug_attach` / `debug_detach` ⚠️ | Liga e desliga o debugger |
| `find_what_accesses` ⚠️ | Mostra quais instruções acessam um valor |
| `save_cheat` | Salva um cheat no PC |
| `list_cheats` | Lista os cheats salvos |
| `toggle_cheat` ⚠️ | Liga ou desliga um cheat salvo |

⚠️ = altera o jogo ou pode travá-lo.

## Cheats
Ficam em `cheats/CUSAxxxxx_VV.VV.json`, com posições relativas ao executável do jogo. Os formatos `.shn`, `.mc4` e
`.ShnExt` não são suportados.

### Exemplo: Infinite Stims
[`examples/CUSA33778_01.03.json`](examples/CUSA33778_01.03.json) mantém os estimulantes de cura no máximo em
STAR WARS Jedi: Survivor (CUSA33778, versão 01.03). Foi criado com este projeto e testado no menu do GoldHEN.

O número é uma variável de script da engine, sem uma instrução própria de "gastar". O cheat desvia o trecho genérico
que resolve essas variáveis e só age quando a posição, o tipo do objeto e uma constante correspondem aos estimulantes.

### Usar no menu do GoldHEN
1. Ative o FTP do GoldHEN (porta 2121).
2. Baixe `/data/GoldHEN/cheats/json/CUSAxxxxx_VV.VV.json`, se existir, e **guarde uma cópia**.
3. Acrescente o seu cheat à lista `mods` desse arquivo. **Não substitua o arquivo**, ou perderá os outros cheats.
4. Envie de volta, feche e reabra o jogo, e desative o FTP.

Atualizar os cheats pelo GoldHEN pode sobrescrever o seu.

## Debugger e firewall
O debugger faz o PS4 abrir uma conexão de volta para o PC na porta TCP 755. **Se o firewall bloquear, o jogo pode
travar e talvez seja preciso reiniciar o console.** No Windows, em um PowerShell de administrador, com o IP do seu PS4:

```powershell
New-NetFirewallRule -DisplayName "ps4debug" -Direction Inbound -Protocol TCP -LocalPort 755 -RemoteAddress 192.168.x.x -Action Allow
```

## Segurança
- Só processos `eboot*` (jogos) podem ser selecionados.
- Cada escrita guarda os bytes anteriores, exceto as repetições do congelamento.
- Um cheat só é ligado se os bytes do jogo forem os esperados, o que evita usá-lo na versão errada.
- As ferramentas são marcadas como leitura ou alteração. Quem pede a confirmação é o cliente MCP: não libere as de
  alteração automaticamente.
- O `ps4debug` não tem senha. Use só em uma rede confiável e nunca exponha o console à internet.

Mesmo assim, o jogo pode travar ou o save pode ser afetado. Salve antes, de preferência em outro slot.

## Problemas comuns
| Problema | O que fazer |
|---|---|
| Debugger: "no permission to open local port 755" | No Android e no Linux, essa porta exige root. As outras ferramentas funcionam |
| Não conecta | Confira se o `ps4debug` está carregado. O IP muda ao trocar entre Wi-Fi e cabo |
| Nenhum jogo encontrado | Abra o jogo antes de `select_game` |
| Tudo falha depois de reabrir o jogo | Chame `select_game` de novo |
| A busca não acha o valor | Tente `f32`, uma busca `unknown` ou sem `max_region_kb` |
| "bytes don't match" ao ligar um cheat | A versão do jogo é outra, ou outro cheat alterou o mesmo trecho |

## Configuração
| Variável | Uso |
|---|---|
| `PS4_IP` | IP padrão do console |
| `PS4_MCP_CHEATS` | Pasta dos cheats (padrão: `cheats`) |
| `PS4_MCP_CONNECTIONS` | Conexões por busca (padrão: 3, ou 1 no Android) |

## Desenvolvimento
```
uv sync
uv run pytest
```
Os testes usam um PS4 simulado e não tocam no console.

| Arquivo | Conteúdo |
|---|---|
| `client.py` | Protocolo do `ps4debug` |
| `scanner.py` | Buscas, feitas no PC |
| `code.py` | Disassembly e assinaturas |
| `cheats.py` | Arquivos de cheat |
| `server.py` | Ferramentas MCP |

## Créditos
- [ps4debug](https://github.com/jogolden/ps4debug), de golden: o protocolo usado aqui
- [Repositório de cheats do GoldHEN](https://github.com/GoldHEN/GoldHEN_Cheat_Repository): o formato JSON
- Pharaoh2k: os cheats públicos de Jedi: Survivor mostraram o trecho genérico usado no exemplo
- [PS4_Cheater](https://github.com/ctn123/PS4_Cheater): a ideia de ler por várias conexões

Implementação própria, sem código desses projetos. Sem vínculo com a Sony, com os criadores dos jogos ou com os
projetos citados.

## Licença
[MIT](LICENSE)
