# WMC Conferência para Windows

Versão PC do app Android WMC Conferência. Especificação completa em `ESPECIFICACAO.md`.

## Como abrir

```
pip install -r requirements.txt
python main.py
```

## Onde ficam os dados

- Configurações: `%APPDATA%\WMC Conferencia\config.json`
- Senha: Gerenciador de Credenciais do Windows (serviço "WMC Conferencia")
- Log das chamadas (XML bruto de ida e volta): `%APPDATA%\WMC Conferencia\logs\soap-AAAA-MM-DD.log`
  (botão "Abrir pasta de logs" em Configurações). A senha aparece mascarada no log.

## Andamento

- [x] Fase 1 — Configurações, verificar status, camada SOAP com log, Login (funcionando no servidor real em 17/11/2026)
- [x] Fase 2 — Conferência de pedidos/romaneios/lotes de carga (`wmc/telas_conferencia.py`, testada com servidor simulado; login e LocalizarProdutos testados no real)
- [x] Fase 2 — conferência real testada com o usuário (pedido 122500, 18/11/2026): leituras por código digitado OK
- [x] Sons novos: `wmc/assets/bipe.wav` (de bip-scanner.mp3) e `erro.wav` (de sonic-error-sound.mp3); antigos em `assets/sons-antigos`. Bipe toca em qualquer leitura aceita (leitor, Enter, botão, código digitado com qualquer quantidade)
- [x] Visual padrão Freedom (abas no topo, tema claro/escuro, atalhos F2/F3/F5/F9/Esc)
- [x] Etiqueta própria por volume (Nº pedido + código do cliente + Volume X/N + Cidade - UF) — `wmc/etiqueta_pedido.py`. Sem valor do pedido (decisão do usuário; o servidor também não manda)
- [x] Código de barras de um produto da lista do pedido (código na descrição; aceita 0 a mais/a menos e falta do
  dígito verificador) vai direto pelo CÓDIGO DO PRODUTO (`_leitura_barras`) — evita os erros de cadastro da WMC
  (cabo CBT003, óculos OC0073/OC0074). Testado no real em 18/11/2026 (122500, óculos com 13 dígitos → Sucesso)
- [x] "Continuar" conferência corrigido: `ProcessarConferindo` (sempre Fault no servidor) derrubava a abertura;
  agora o erro é ignorado em `api.processar_conferindo`. Testado no real (122500) em 18/11/2026
- [x] Todas as horas do programa em horário de Brasília (UTC-3 fixo) — `wmc/hora.py` (`agora()`, `hoje()`)
- [x] Início e tempo da conferência no topo da leitura (pedidos e entradas) e no resultado. O servidor não informa a
  hora de início: fica em `%APPDATA%\WMC Conferencia\inicios_conferencia.json` (Continuar mantém, Reiniciar zera, 7 dias)
- [x] Lupa (F3) acha por nome, código do produto (inteiro/parte) e código de barras em qualquer formato
  (`_pesquisar_produtos`: lista do pedido + LocalizarProdutos com formatos alternativos + LocalizarCodProduto).
  O LocalizarProdutos do servidor só procura na DESCRIÇÃO.
- [x] Código de barras recusado ("não localizado"), para TODOS os produtos: (1) código na descrição de produto do
  pedido → pelo código do produto; (2) pesquisa no cadastro (LocalizarProdutos, 2 formatos) → produto do pedido →
  pelo código do produto; (3) outro formato do código de barras; (4) "Tirar do volume". Testado no real em 18/11/2026.
- [x] Atalhos do rodapé clicáveis (conferência e inventário); resumo do F9: Enter = Conferi / Sim, Esc = Voltar / Não
- [x] Resultado da conferência: Enter = Continuar, Esc = Voltar (na pergunta final, Enter = Sim)
- [x] Fase 3 — Conferência de Entradas + Lotes (`wmc/api_entradas.py`, `wmc/telas_entradas.py`; testada com servidor simulado)
- [x] Conferência de pedidos (18/11/2026): linhas em colunas (Pedido | Lida | Situação), cartão "Produtos que passaram", som de acerto (`acerto.wav`) só quando o servidor confirma e o produto não passou; passou = som de erro; leitura errada mostra o código lido e o produto (lista do pedido ou LocalizarProdutos)
- [x] Leitura recusada pelo servidor vai para o cartão "Tirar do volume" (com o produto identificado); passou = "Tirar o excesso"; Continuar (F9) mostra o resumo (fora do pedido, a mais, faltando, certos)
- [x] Leitor "inteligente" (`CapturaLeitor` em `wmc/leitor.py`): o bipe vai para o código de barras com o foco em qualquer lugar da tela de leitura, menos na Pesquisa (e código/quantidade no modo Digitar)
- [x] Cliente no topo (código, nome, cidade/UF) via `LocalizarVolumes` — testado no real (pedido 122500 → 4201 POSTO SONHO MEU LTDA, Criciúma/SC); ligado por padrão
- [x] Tela compacta (linha única por produto, fontes/margens menores); botão "Enviar conferência (F9)" abre o resumo com confirmação dupla
- [x] F1 na conferência: digita a quantidade, Enter, e o próximo código de barras lido vai sozinho com essa quantidade (depois volta para 1). No modo Digitar (F2) não há campo de quantidade: código do produto + Enter envia com 1, ou com a quantidade do F1; lista de produtos mais estreita
- [x] Fase 4 — Inventário Estoque no servidor WMC (`wmc/api_inventario.py`, `wmc/telas_inventario.py`; testado com servidor simulado; no real só consultas: config = inv_finalizar F, inv_exib_estoque F)
- [ ] Fase 4 — testar um inventário real com o usuário
- [x] **Atualização automática pelo GitHub** (25/11/2026, `wmc/atualizador.py`, versão 0.3.0): o .exe olha o
  repositório público `guhsb/WMC-CONFERENCIA` (Releases) ao abrir e a cada 6 h; achando versão maior, baixa
  `WMC Conferencia.exe.novo` ao lado do .exe (confere tamanho, "MZ" e SHA-256) e troca ao abrir de novo, ou na hora
  se a pessoa aceitar quando o programa estiver parado (login, tela inicial vazia, Etiquetas, Meu Dia). Nunca no
  meio de conferência. Log em `%APPDATA%\WMC Conferencia\logs\atualizacao.log`. O quiosque libera escrita em
  `C:\Program Files\WMC Conferencia`.
  **Publicar versão nova:** `Enviar para GitHub.bat` › **S** (sobe a versão: cada número de 0 a 9, 0.3.9 → 0.4.0,
  0.9.9 → 1.0.0 — `subir_versao.py`) › copia o código para o clone `Documentos\GitHub\WMC-CONFERENCIA` (sem `docs`
  e `ESPECIFICACAO.md`) › GitHub Desktop: Commit + Push. O GitHub Actions (`.github/workflows/gerar-exe.yml`) gera o
  .exe no Windows dele e publica a Release `v<versão>` sozinho; push sem subir a versão não publica nada.
  PCs com versão antiga (0.2.0, sem atualizador) precisam receber a 0.3.0 na mão uma vez.
- [x] Aba **Meu Dia** (25/11/2026, `wmc/telas_meu_dia.py` + `wmc/produtividade.py`): o conferente vê os pedidos que
  finalizou no dia, o tempo de cada um, o total bipando, a média e o mais rápido/demorado (escolhe o dia).
  Guardado só neste PC em `%APPDATA%\WMC Conferencia\historico_conferencias.json` (120 dias). A tela inicial da
  Conferência mostra "Seu dia: …" e a leitura tem a coluna "Hoje: pedidos · bipando" ao vivo
- [x] Escolha de sons (25/11/2026): Configurações › Som de acerto / Som de erro (Padrão, Mario, Pacman, Pokémon, Sonic, Faustão),
  com botão Ouvir. Som novo = WAV em `wmc/assets/sons/acerto|erro/<Nome>.wav` (MP3 convertido) + gerar o .exe
- [x] Modo quiosque (pasta `quiosque`, 24/11/2026): INSTALAR.bat / DESFAZER.bat usam o Acesso Atribuído do Windows
  (Pro/Enterprise/Education; Win10 1809+ ou Win11 22H2+), usuário automático "Conferencia WMC", só o app + barra de
  tarefas (Wi-Fi/volume). Aplica via tarefa agendada como SYSTEM. XML conferido; **ainda não testado num PC real**.
  3 programas liberados: WMC Conferência (AutoLaunch), App Freedom (copiado p/ C:\Program Files\Freedom, atalho
  `--portatil`, pasta com escrita p/ Usuários p/ se atualizar sozinho) e WMC (achado pelos atalhos do PC ou escolhido).
  msedgewebview2.exe liberado por versão; tarefa "quiosque (verificar)" reaplica se a versão mudar.
- [x] Aba Etiquetas (`wmc/telas_etiquetas.py`): lista as feitas recentemente (histórico em `%APPDATA%\WMC Conferencia\etiquetas.json`, últimas 300), "Imprimir de novo" e "Nova etiqueta" pelo Nº do pedido
- [x] Etiqueta da conferência: código do cliente e Cidade/UF travados (🔒); só destravam se o servidor não trouxer o dado

Para abrir sem comando: dois cliques em `Abrir WMC Conferencia.bat`.

## Programa (.exe)

- Pronto em `dist\WMC Conferencia.exe` (arquivo único, ~52 MB, não precisa de Python). Gerado em 18/11/2026.
- Para gerar de novo depois de mudanças: dois cliques em `Gerar EXE.bat` (PyInstaller, `--onefile --windowed`).
- Em outro PC: copiar só o `.exe`. Configurações, senha e histórico de etiquetas ficam em cada PC
  (`%APPDATA%\WMC Conferencia` e Gerenciador de Credenciais), então é preciso configurar o servidor e fazer login lá.

## Confirmado com o servidor real

- Estorno (quantidade negativa) **zera o produto**, qualquer que seja a quantidade enviada. Por isso "Tirar o excesso"
  mostra quanto tirar, e depois de "Já tirei" zera e lança de novo a quantidade do pedido.
- Cadastro de código de barras é inconsistente: CBT003 = 0735810177481 (13), óculos OC0073/OC0074 = 789300229525 /
  789300229532 (12, sem dígito verificador). O programa tenta a outra forma (12↔0+13, 13→sem último dígito) só quando
  o servidor diz "não localizad".
- Óculos OC0073 por código de barras: "Fator de conversão não localizado para o código de barras" (cód. 25) e o servidor
  ZEROU a quantidade lida (teste 18/11/2026). Problema de cadastro na WMC; o programa avisa e manda lançar pelo código do produto.
- `ProcessarConferindo` sempre dá Fault "Invalid pointer operation" (desde 17/11) — erro do servidor; ignorado, como no app.
- Troca dentro do pedido de venda (ex. 122550): `LocalizarPed_Prods` NÃO marca troca; o item vem como produto normal
  (quantidade somada). Troca vai na caixa e é bipada normalmente.
- `LocalizarVolumes` não traz a rede do cliente (só cliente, endereço, vendedor, conferente, obs).

- JSON compacto, `type` = `UJsonClasses.` + nome da classe Java (ex.: `ConfigVO`).
- Senha em MD5 com letras MAIÚSCULAS.
- `DataCompilacao` sempre dá erro no servidor ("Invalid argument to date encode") — problema da WMC.
- [ ] Fase 3 — Entradas e lotes
- [ ] Fase 4 — Inventário
- [ ] Fase 5 — Etiquetas e Localizar Produtos
- [x] Fase 6 — Gerar .exe (`dist\WMC Conferencia.exe`, `Gerar EXE.bat`)

## Pontos a confirmar com o servidor real

- Envelope SOAP aceito pelo servidor (ver o log).
- Senha em MD5 minúsculo (atual) ou maiúsculo — `wmc/soap.py`, função `md5`.
- Campos que o `login` espera no JSON — `wmc/api.py`, `json_config`.
- Formato da resposta do `login` (hoje espera `{"cod": 1, "msg": ...}`).
- Opções de *Padrão Leitura* e *Leitura Manual - Campo Foco* (hoje campos livres).

## 02/12/2026 — Vários pedidos juntos + Meu Dia pelo banco

**Vários pedidos juntos (mesmo cliente):** na tela Conferência, bipe/digite o pedido e Enter → entra na
lista; bipe o próximo e Enter; **Enter com o campo vazio = iniciar** (ou os botões "+ Adicionar" /
"Iniciar"). Cada pedido vira uma conferência no servidor WMC e ganha uma aba na leitura. Cada bipe vai
para o **1º pedido da lista que ainda precisa do produto**; completou, vai para o próximo (quantidade do
F1 é dividida). Código de barras desconhecido: vai ao 1º pedido; se recusado, tenta o próximo; o programa
aprende o produto e, se passou num pedido enquanto outro precisa, leva o excesso sozinho. Enviar (F9) só
com TODOS certos; uma etiqueta só, com os outros pedidos em "Pedidos que vão junto".
Toda chamada ao servidor leva o nº da conferência do próprio pedido (`json_config(nrolote=...)`).

**Meu Dia pelo banco:** o programa abre o próprio túnel SSH (wmc/tunel.py, sem PuTTY) e lê CONFERENCIAS
(+ PEDIDOS, CLIENTES, CONFERENCIASLEITURA) só do login de quem está conectado (USUARIOS.LOGIN) —
inclui o celular e outros PCs. O GitHub é PÚBLICO: nenhuma senha no código. Cada PC recebe uma **chave
de acesso** (WMCB1:...) em Configurações › Banco de dados (fica no cofre do Windows, por usuário do
Windows — no quiosque, colar logado no usuário do quiosque). Gerar a chave: `python docs\gerar_chave_banco.py`
(lê %USERPROFILE%\.freedom; grava em %USERPROFILE%\.freedom\wmc-conferencia-chave.txt). Sem chave, o Meu
Dia usa o histórico local como antes. Pedidos conferidos juntos contam o tempo uma vez só.
