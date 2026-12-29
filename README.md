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
| **Debugger** | Anexar, vigiar escrita e desligar testados em console real, pela biblioteca (`client.py`) no Android com root. As ferramentas `debug_attach` e `find_what_accesses` só no PS4 simulado |
| Android (Termux) | Testado em console real. Só o debugger exige root |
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

### Android (Termux)
Testado no Android com Python 3.14. Conexão, busca, leitura, escrita e cheats funcionam sem root. O debugger
exige root; veja [Debugger no Android](#debugger-no-android-com-root).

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

### Debugger no Android com root
O `ps4debug` sempre liga de volta na porta 755, que o Android reserva ao root. Em vez de rodar o projeto como root,
desvie essa porta para uma comum, só para o IP do PS4 (celular no Wi-Fi):

```
su -c 'iptables -t nat -A PREROUTING -i wlan0 -p tcp -s IP_DO_PS4 --dport 755 -j REDIRECT --to-ports 7755'
```

Registre o servidor com `PS4_MCP_DEBUG_PORT=7755`. Ao terminar, remova a regra trocando `-A` por `-D`. Ela também
some ao reiniciar o celular.

Para testar o caminho sem tocar no jogo, abra a porta 7755 no celular e use o FTP do GoldHEN em modo ativo
(`PORT`), apontando para a porta 755 do celular: se a conexão chegar, a regra funciona.

## Fazer um mod menu
Um cheat em JSON se liga pelo menu do GoldHEN. Um **mod menu** é um plugin `.prx` que roda dentro do jogo e liga os
cheats por um atalho no controle. Há um exemplo completo, com painel na tela, para Jedi: Survivor 01.03:
[Jedi Menu](https://github.com/LeonardoLimaMH/MyCheats/tree/main/PS4/CUSA33778/modmenu). O README dele tem os comandos
para montar as ferramentas no Android (Termux). Este servidor MCP **não** gera o plugin: ele ajuda a achar e testar o que
vai dentro dele.

### Ferramentas
- [GoldHEN Plugins SDK](https://github.com/GoldHEN/GoldHEN_Plugins_SDK): hooks, patches e acesso à memória
- [OpenOrbis](https://github.com/OpenOrbis/OpenOrbis-PS4-Toolchain): cabeçalhos e bibliotecas do PS4
- [create-fself](https://github.com/OpenOrbis/create-fself): gera o `.prx`
- `clang` e `ld.lld`
- [Exemplos oficiais de plugins](https://github.com/GoldHEN/GoldHEN_Plugins_Repository)

### Passo a passo
Faça uma etapa por vez e teste cada uma no console antes da próxima.

1. **Cheats primeiro.** Ache e teste cada cheat com o MCP e salve no JSON. O menu só liga e desliga o que já funciona.
2. **Plugin mínimo.** Mostre uma notificação em `plugin_load`. Isso prova a compilação e o carregamento.
3. **Instale.** Com o jogo fechado, envie o `.prx` para `/data/GoldHEN/plugins/`. Guarde uma cópia do
   `/data/GoldHEN/plugins.ini`, acrescente o trecho abaixo e ative o Plugins Loader no GoldHEN.
   ```
   [CUSA00000]
   /data/GoldHEN/plugins/meu_menu.prx
   ```
4. **Controle.** Intercepte `scePadRead` e `scePadReadState`, como no exemplo `gamepad_helper`. Use uma combinação que
   o jogo não use (por exemplo L3 + R3) e, com o menu aberto, zere botões e analógicos antes de devolver ao jogo.
5. **Ligar e desligar.** Grave com `sys_sdk_proc_rw`. Antes de escrever, confira se os bytes atuais são os originais
   (ou os do cheat). Ao ligar, grave o code cave antes do desvio; ao desligar, devolva só o desvio.
6. **Interface.** Comece com notificações. Depois desenhe o painel.

### Desenhar o painel em jogos Unreal
Em vez de escrever no framebuffer, deixe o próprio jogo desenhar:
1. Pelas tabelas de reflexão, ache as funções `DrawRect` e `DrawText` da classe `HUD` e, nelas, a função nativa que
   cada uma chama.
2. Com o jogo aberto, ache o objeto da HUD e a tabela de funções (vtable) dele.
3. Ache nessa tabela a função chamada a cada quadro para desenhar (`PostRender`) e troque a entrada pela sua: chame a
   original e desenhe depois.

Os endereços e a posição do `Canvas` dentro da HUD mudam de jogo para jogo e de versão para versão. Confira os bytes
antes de trocar a entrada e, se não baterem, não instale o painel.

### Chamar funções do próprio jogo
Alguns recursos não saem só trocando bytes: teleportar, salvar ou viajar é mais seguro pedindo ao jogo que faça. O
exemplo é o `main.c` e o `local.h` do Jedi Menu. Os passos valem para jogos Unreal.

**Regra principal:** chame na thread do jogo. O controle só registra o pedido; quem executa é o seu hook de
`PostRender`, no quadro seguinte.

1. **Ache a função pelo nome.** As tabelas de reflexão ligam o nome a uma função `exec`, que lê os argumentos e chama a
   função nativa. É a nativa que você quer. A reflexão também informa os parâmetros e a posição dos campos.
2. **Entenda os argumentos no disassembly.** O primeiro costuma ser o próprio objeto (`rdi`). Vetores podem ir por
   ponteiro e estruturas grandes, como um `FTransform`, vão por valor na pilha.
3. **Funções virtuais:** chame pela entrada da tabela do objeto e confira se ela aponta para o endereço esperado. Isso
   também evita chamar a função no objeto errado, como uma montaria no lugar do personagem.
4. **Funções Blueprint** não têm código nativo. Chame `ProcessEvent(objeto, função, parâmetros)`, outra entrada da
   tabela do objeto. Para achar a posição dela, veja como o jogo dispara um evento, por exemplo `ReceiveDrawHUD` na HUD.
5. **Ache os objetos na hora do pedido.** Percorra a lista global de objetos (`GUObjectArray`) e compare o nome da
   classe. Endereços de objetos e índices de nomes mudam a cada abertura e a cada mapa: não os fixe no código.
6. **Ensaie lendo.** Com o jogo aberto, refaça pelo MCP o mesmo caminho de ponteiros do plugin, só lendo, antes de
   instalar.

**Procure quem o jogo usa.** No Jedi: Survivor, chamar a função do mapa abria a viagem rápida, mas escolher o destino
não fazia nada. Lendo os eventos do objeto com o mapa aberto do jeito normal, vimos que um gerenciador se inscrevia
neles. Chamar a função de abertura do gerenciador resolveu. Se uma chamada funciona pela metade, compare o estado do
jogo com o do caminho normal.

Também convém saber o que a função **não** faz: a de salvar aceita uma posição, mas ao carregar o jogo colocou o
personagem no último ponto de meditação. Teste o resultado, não só a chamada.

### Cuidados que aprendemos
- **Alinhe a pilha.** Compile com `-mstackrealign` e marque as funções chamadas pelo GoldHEN ou pelo jogo com
  `__attribute__((force_align_arg_pointer))`. Sem isso o jogo quebrou com `SIGBUS` ao carregar o plugin.
- **Confira o `title_id` e a versão** do jogo antes de aplicar qualquer coisa.
- **Teste a lógica fora do console**, com memória simulada. Isso não substitui o teste no PS4: o erro de alinhamento
  acima passou por todos os testes.
- **O FTP do GoldHEN descriptografa o arquivo ao baixar.** Compare o tamanho, não o conteúdo.
- **Se o jogo não abrir**, tire as linhas do plugin do `plugins.ini` por FTP.
- **Não ligue o mesmo cheat** pelo menu do GoldHEN e pelo plugin.
- **Não publique bytes de cheats de outras pessoas** sem permissão.

## Estabilidade do console
Observado em um console (FW 9.00). Cada item tem o seu grau de certeza:

- **Mapa de memória muito grande derruba o console.** O `ps4debug` monta a resposta dentro do `SceShellCore`, que
  tem 16 MB de heap. Com 95.293 regiões, a alocação falhou, o processo caiu e foi preciso reiniciar (confirmado no
  log do kernel). O servidor agora pede o mapa uma só vez por `select_game` quando há mais de 40.000 regiões. O
  primeiro pedido ainda pode falhar.
- **Memória compartilhada com a GPU.** Um jogo teve uma falha de página da GPU durante uma busca que lia essa
  memória. A causa não foi provada. Por precaução, as buscas agora a ignoram (bits `0x10`/`0x20` da proteção).
- O log do kernel do GoldHEN (porta 3232) ajuda a descobrir a causa de uma queda. Grave-o antes de testar.

## Quando o número não se deixa achar
Alguns valores são recalculados pelo jogo (no teste: saldo de loja = coletado menos gasto). Alterar a cópia não
adianta, porque ela é sobrescrita. Em jogos Unreal Engine 4, o caminho que funcionou foi:

1. Achar uma cópia pela busca e vigiar quem escreve nela com o debugger.
2. Ler a tabela de nomes da engine (`FNamePool`) para saber o que são os identificadores ao redor.
3. Achar a função de script (Blueprint) que calcula o valor e interceptar a gravação do resultado, comparando o
   **nome** da função, e não o índice.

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
| Debugger: "no permission to open local port 755" | No Android e no Linux, essa porta exige root. No Android, veja [Debugger no Android](#debugger-no-android-com-root) |
| O console trava ao listar a memória ou buscar | Veja [Estabilidade do console](#estabilidade-do-console) |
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
| `PS4_MCP_DEBUG_PORT` | Porta local do debugger (padrão: 755) |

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
