# Vlad Tepes Dracula — Patch de alta resolução: guia técnico

Este documento explica **o que** o patch altera no `Dracula.exe`, **onde** (endereços) e **porquê**.
Serve de referência para mais tarde e para perceber o que se passa se algo correr mal.

> Todos os endereços são **endereços virtuais (VA)**, como aparecem num disassembler
> (IDA, Ghidra, x64dbg). A imagem carrega em `0x400000`.
> `W` e `H` são a largura e a altura escolhidas no patcher (ex.: 1920×1080).

---

## Índice

1. [Visão geral](#1-visão-geral)
2. [Como o jogo funciona por dentro](#2-como-o-jogo-funciona-por-dentro-o-que-foi-preciso-perceber)
3. [Fórmulas usadas](#3-fórmulas-usadas)
4. [A secção nova `.hires` (código injectado)](#4-a-secção-nova-hires-código-injectado)
5. [Lista completa das alterações](#5-lista-completa-das-alterações)
6. [O que ficou de propósito por alterar](#6-o-que-ficou-de-propósito-por-alterar)
7. [Limites das resoluções](#7-limites-das-resoluções)
8. [Processo de raciocínio e depuração](#8-processo-de-raciocínio-e-depuração)
9. [Formato dos saves (editor)](#9-formato-dos-saves-referência-do-editor)
10. [Códigos de batota por dentro](#10-códigos-de-batota-por-dentro)
11. [Se algo correr mal](#11-se-algo-correr-mal)

---

## 1. Visão geral

**O problema:** o jogo foi escrito para 640×480 fixos. A batalha mostra só 12×12 quadrados do mapa
(o painel da esquerda ocupa 160 px). Esse 640×480 não está guardado num único sítio:
está espalhado por **centenas de constantes** no código, como 639, 479, 600, 116 e 11.

**A abordagem:**

* **Mudança de modo dinâmica.** O jogo continua a arrancar a 640×480: menus, mapa estratégico,
  vídeos e conselho ficam como estavam. Só quando entra numa **batalha** é que o código injectado
  muda o DirectDraw para W×H. Ao sair, volta a 640×480.
* **Reescrever as constantes da batalha.** Cada constante que depende do tamanho do ecrã ou da
  área de jogo foi encontrada e substituída pelo valor calculado para W×H. São 207 locais no total.
* **Código novo** numa secção PE acrescentada (`.hires`), para o que não cabe numa simples troca de
  números: a mudança de modo, a limpeza dos rastos do cursor e as teclas de pausa alternativas.

**Segurança do patcher:** antes de escrever, `patch_dracula.py` **confirma os bytes originais** em cada
endereço. Se algum não bate certo (outra versão do exe, ou exe já com patch), não escreve nada e mostra
uma mensagem de erro.

SHA-256 do `Dracula.exe` original usado:

```
ceda4224c82ab6d9d80a6cc7be19ff677aa27688d3427999f8d85f96c2c8a904
```

---

## 2. Como o jogo funciona por dentro (o que foi preciso perceber)

### Máquina de estados

A variável global **`0x5e9ca8`** diz em que ecrã o jogo está:

| Valor | Ecrã |
|---|---|
| 0 | Menu principal |
| 1 | Mapa estratégico (condados) |
| 2 | **Batalha** |
| 3 | Pausa (só existe dentro da batalha) |
| 4 | Vídeo |

O ciclo principal passa por um *dispatcher* em **`0x415e86`**:
`mov eax,[0x5e9ca8]` seguido de um salto pela tabela `0x415f4c`.
Este é o ponto ideal para um gancho: corre **uma vez por frame**, seja qual for o ecrã.

### Gráficos (DirectDraw, 8 bits)

| Endereço | Conteúdo |
|---|---|
| `0x5ea72c` | Objecto `IDirectDraw` |
| `0x5ea750` | Superfície primária (com cadeia de *flip*) |
| `0x5ea754` | *Back buffer* (onde se desenha) |
| `0x5ea758` | Folha de sprites |
| `0x5ea75c` | Superfície *cache* (cópia do ecrã; criada por `sub_41b530(w,h)`) |
| `0x5ea704` | Paleta |
| `0x5ea518` / `0x5ea51c` | Largura / altura do modo actual |
| `0x5ea740` | Bits por pixel |
| `0x46b7a8` | RECT do ecrã inteiro `{0,0,640,480}`, usado nas cópias da cache |
| `0x49219c` | Flag "redesenhar tudo" |

A função de cópia **`0x41bb20`** (BltFast) e a variante com *colour key* **`0x41bb70`** **não fazem
recorte**: quem as chama é que limita as coordenadas com constantes (639, 479…). É por isso que
há tantas constantes para mudar.

### Batalha

| Endereço | Conteúdo |
|---|---|
| `0x58fcd0` | Objecto da batalha |
| `0x5e7728` / `0x5e772c` | Scroll: quadrado X / Y do canto superior esquerdo (base+0x57a58 / base+0x57a5c) |
| `0x58fcc8` / `0x58fccc` | Posição do rato X / Y |

O mapa tem **128×128 quadrados de 40 px**. Na versão original, a vista começa em x=160 e mostra 12×12
quadrados (480/40 = 12). O scroll máximo é então 128−12 = **116**, um número que aparece em muitos
sítios.

---

## 3. Fórmulas usadas

| Símbolo | Fórmula | Original (640×480) | Exemplo 1920×1080 |
|---|---|---|---|
| VX | (W−160)/40, quadrados visíveis na horizontal | 12 | 44 |
| VY | H/40, quadrados visíveis na vertical | 12 | 27 |
| MX | 128−VX, scroll máximo X | 116 | 84 |
| MY | 128−VY, scroll máximo Y | 116 | 101 |

Por isso **W−160 e H têm de ser múltiplos de 40**: a vista tem de mostrar um número inteiro de quadrados.

---

## 4. A secção nova `.hires` (código injectado)

O patcher acrescenta uma secção PE com estas características:

* VA `0x7a5000`, tamanho `0x1000`;
* flags `0xE0000020` (código, leitura, escrita, execução).

O cabeçalho PE é actualizado: número de secções e SizeOfImage.

| Endereço | Tamanho | Conteúdo |
|---|---|---|
| `0x7a5000` | 16 | Dados: `W, H, 640, 480` (4 inteiros) |
| `0x7a5010` | 348 | **MODESWITCH**: troca de resolução |
| `0x7a5170` | 124 | **FRAME_CODE**: gancho por frame (troca de modo + limpeza dos rastos) |
| `0x7a51f0` | 32 | **PAUSEKEY**: aceita Pause, F9 e F11 |
| `0x7a5240`+ | — | "Mini-caves": pequenos trechos para registos partilhados (ver §5.3) |
| `0x7a5f00`+ | — | Contadores/resultados de diagnóstico (útil com um debugger) |

### 4.1 MODESWITCH (`0x7a5010`)

O dispatcher (`0x415e86`) tinha `mov eax,[0x5e9ca8]` (5 bytes: `a1a89c5e00`).
Esses 5 bytes passam a ser `call 0x7a5170` (FRAME_CODE), que por sua vez chama MODESWITCH.
MODESWITCH devolve o estado em EAX, tal como a instrução original fazia.

Lógica:

```
estado = [0x5e9ca8]
se estado == 3 (pausa): não mexe em nada        ; a pausa fica na resolução da batalha
alvo = (estado == 2) ? (W,H) : (640,480)
se modo actual [0x5ea518],[0x5ea51c] != alvo:
    switchmode(alvo)
devolve estado em EAX
```

`switchmode(w,h)`:

1. Liberta (`Release`, vtable+8) a cache `0x5ea75c`, o back buffer `0x5ea754` e a primária `0x5ea750`.
2. Guarda w,h em `0x5ea518/0x5ea51c` **e** no RECT do ecrã `0x46b7b0/0x46b7b4`. Assim, todas as cópias
   "ecrã inteiro" passam a usar o tamanho novo.
3. `IDirectDraw::SetDisplayMode(w, h, bpp)` (vtable+0x54).
4. `CreateSurface` (vtable+0x18) da primária com as mesmas flags do jogo original:
   * DDSD size 0x6c;
   * flags CAPS|BACKBUFFERCOUNT;
   * 1 back buffer;
   * caps 0x218 = PRIMARY|FLIP|COMPLEX.
5. `GetAttachedSurface` (vtable+0x30) obtém o back buffer.
6. `SetPalette` (vtable+0x7c) volta a pôr a paleta `0x5ea704`.
7. Recria a cache com a função do próprio jogo: `0x41b530(w,h)`.
8. Activa o flag de redesenho `0x49219c = 1`.

Os HRESULTs ficam guardados em `0x7a5f04…0x7a5f14` e o número de trocas em `0x7a5f00`.
Isto foi útil nos testes: dá para ler na memória se algo falhou.

O código-fonte em assembly está em `asm/modeswitch.py` na pasta de trabalho.

### 4.2 FRAME_CODE (`0x7a5170`): os rastos do cursor

```
call MODESWITCH
se estado == 2 e altura actual > 480 e back buffer != NULL:
    Blt COLORFILL a preto no back buffer, rect (0,480)-(160,H)
ret  (EAX = estado)
```

**Porquê:** o painel esquerdo da batalha tem 160×480. Com H>480, fica por baixo dele uma faixa
(x<160, y≥480) que o jogo **nunca redesenha**, porque no original essa zona não existia. O cursor e as
setas de scroll desenhados ali iam-se acumulando e ficavam "réplicas". Pintar essa faixa de preto
em cada frame resolve o problema.

Detalhes da chamada: `IDirectDrawSurface::Blt` (vtable+0x14), flags `0x01000400`
(DDBLT_COLORFILL|DDBLT_WAIT), DDBLTFX com dwSize=100 e cor 0.

### 4.3 PAUSEKEY (`0x7a51f0`)

No WndProc, em `0x41d409`, o jogo faz `cmp ebp,0x13` (VK_PAUSE) / `jne 0x41d4e4`.
Isto foi substituído por `jmp 0x7a51f0` + 4 NOPs. O código novo é este:

```
cmp ebp,0x13 ; je 0x41d412     ; Pause/Break
cmp ebp,0x78 ; je 0x41d412     ; F9
cmp ebp,0x7a ; je 0x41d412     ; F11
jmp 0x41d4e4                   ; outra tecla: caminho original
```

F9 e F11 foram escolhidas porque **não estavam a ser usadas** pelo jogo. Já estavam ocupadas:

* F1;
* F2–F8, que gravam com Ctrl;
* F12;
* as setas.

---

## 5. Lista completa das alterações

Notação: `endereço: original → novo`. Em quase todos os casos só muda o **valor imediato** da
instrução. O opcode e o comprimento ficam iguais, por isso o resto do código não se desloca.

### 5.1 Ganchos e pausa

| Endereço | Bytes originais | Novo | Razão |
|---|---|---|---|
| `0x415e86` | `a1 a89c5e00` (`mov eax,[0x5e9ca8]`) | `call 0x7a5170` | Gancho por frame (troca de modo + rastos) |
| `0x41d409` | `83fd13 0f85d2000000` | `jmp 0x7a51f0` + nops | Teclas de pausa F9/F11 |
| `0x415f15` | `push 215` | `push H/2−25` | Centra verticalmente o sprite "Pausa" (120×50) |
| `0x415f1a` | `push 320` | `push W/2−60` | Centra horizontalmente o sprite "Pausa" |

O RECT `0x46b7a8` = `{0,0,640,480}` só é **verificado** pelo patcher. Quem o altera, em tempo de
execução, é a MODESWITCH.

### 5.2 Limites de scroll: `116 → MX` / `116 → MY`

O scroll não pode passar de 128 − quadrados visíveis. Com mais quadrados visíveis, o limite tem de
baixar. Se isto não fosse corrigido, dava para fazer scroll para fora do mapa e lia-se memória lixo.

* `0x44c360`, `0x44c365`, `0x44c372`, `0x44c377`, `0x44c398`, `0x44c39d`, `0x44c3c2`, `0x44c3cf`:
  clique no minimapa.
* `0x44db01`, `0x44db06`, `0x44db22`, `0x44db27`: centrar numa unidade.
* `0x44dc4a`, `0x44dc4f`, `0x44dc6b`, `0x44dc70`: centrar num evento.
* `0x44eada`, `0x44eadf`, `0x44eb01`, `0x44eb06`: teclas de seta.
* `0x45108d`, `0x451092`, `0x4510ae`, `0x4510b3`.
* `0x452aef`, `0x452be9`.
* `0x44890c`, `0x448912`, `0x448928`, `0x44892e`: posição inicial da câmara.
* `0x448a05`, `0x448a0b`, `0x448a21`, `0x448a27`.

Em cada par, um é X (→MX) e o outro é Y (→MY).

### 5.3 Limites com registo partilhado (precisaram de *mini-caves*)

Nestes sítios, o compilador carregou **um único** registo com 116 e usou-o tanto para X como para Y.
Como MX ≠ MY em ecrãs não quadrados, o valor não pode ser só trocado:

1. O `mov reg,116` passa a `mov reg,MX`, para o eixo X.
2. A instrução antes da comparação Y é substituída por um `call` para uma mini-cave em `0x7a5240+`.
   A mini-cave repõe o que essa instrução fazia (`mov eax,[base+0x57a5c]`) e carrega `reg = MY`.

| `mov reg,116` | Cave chamada a partir de |
|---|---|
| `0x44fdd0` | `0x44fde9` |
| `0x44fedb` | `0x44fefc` |
| `0x451ec3` | `0x451edc` |
| `0x45319b` | `0x4531bc` |
| `0x44ba87` | `0x44baae` |

**Scroll pelas margens do ecrã** (rato encostado à borda): é o mesmo caso.

* `0x4520cc`: `mov edx,116` passa a MX.
* A cave chamada em `0x4520f5` faz `mov esi,[0x58fccc]` (o original) e `mov edx,MY`.

### 5.4 Centrar a câmara: `sub eax,6 → VX/2` ou `VY/2`

O jogo centra a vista numa unidade subtraindo metade dos quadrados visíveis (12/2 = 6).

* X: `0x4488dc`, `0x4489d5`, `0x44ba56`, `0x44daab`, `0x44dbf4`.
* Y: `0x4488f7`, `0x4489f0`, `0x44ba84`, `0x44dae6`, `0x44dc2f`.

### 5.5 Minimapa

| Endereço | Original | Novo | Razão |
|---|---|---|---|
| `0x44c352` | `add edx,-0x15` (−21) | −(15+VY/2) | Clique no minimapa centra a vista (Y) |
| `0x44c355` | `lea eax,[ecx-0x15]` | −(15+VX/2) | Idem (X) |
| `0x44fe1f`, `0x44fe22`, `0x44fe4d`, `0x44fe50`, `0x44fe7e`, `0x44feac` | `0x1d` (29 = 17+12) | 17+VX / 17+VY | Tamanho do rectângulo branco que mostra a área visível no minimapa |

O 17 é o deslocamento do minimapa dentro do painel.

### 5.6 Ciclos de desenho do terreno, nevoeiro e unidades: `600 → W−40`, `440 → H−40`

Os ciclos que percorrem os quadrados visíveis terminam na última coluna/linha de quadrados
(x=600, y=440 no original). Se isto não for alterado, a vista nova fica em grande parte vazia ou com lixo.

* `0x44ffac`, `0x44ffc8`
* `0x452047`, `0x452067`
* `0x452d9c`, `0x452dc0`
* `0x452ede`, `0x452ef1`
* `0x453029`, `0x4530c2`
* `0x45316c`, `0x453173`
* `0x4533a0`, `0x45352d`
* `0x45370f`, `0x45389e`
* `0x453ab4`, `0x453c6f`
* `0x453e26`, `0x453e52`
* `0x4540cb`, `0x4540de`
* `0x41177b`, `0x411793`
* `0x41186e`, `0x411886`

### 5.7 Índice da última linha/coluna: `+11 → VX−1` / `VY−1`

O mesmo problema, mas contado em quadrados (12 − 1 = 11) em vez de píxeis:

* `0x452d45`, `0x452e73`, `0x452fb2`
* `0x453057`, `0x4530f2`, `0x4530f5`
* `0x4533b8`, `0x453715`, `0x453aa3`
* `0x453c67`, `0x453e3f`, `0x453e4a`

### 5.8 Visibilidade de edifícios: `+12 → VX` / `VY`

`0x41153a` (X) e `0x411556` (Y). Sem esta correcção, os edifícios fora dos 12×12 originais não eram
desenhados.

### 5.9 Painel esquerdo

`0x45410b`: `480 → H`. Altura da cópia do fundo do painel. O painel em si continua a ter 480 px de
arte; a faixa abaixo é tratada pelo FRAME_CODE (§4.2).

### 5.10 Recorte no ecrã: `639 → W−1`, `479 → H−1`

Como a BltFast do jogo não recorta, cada desenho (sprites de unidades, setas, cursor, projécteis,
explosões, rectângulo de selecção…) compara as coordenadas com 639/479 antes de desenhar.
Se estes valores não forem alterados, nada aparece para lá dos 640×480.

**639 → W−1:**

* `0x41176f`, `0x411862`
* `0x44be34`, `0x44beff`, `0x44c2f2`, `0x44c455`, `0x44c867`, `0x44ca70`, `0x44cd70`, `0x44cf24`
* `0x44d1a2`, `0x44d1a9`
* `0x4520e1`, `0x45274c`, `0x4527c1`, `0x452886`, `0x4529aa`
* `0x4553c1`, `0x45550a`, `0x455550`, `0x455557`, `0x4555d1`, `0x4555d9`, `0x4555ec`, `0x4555f3`
* `0x4557c3`, `0x4557cb`, `0x455c73`, `0x455e69`, `0x455eec`
* `0x456305`, `0x456432`, `0x456533`

**479 → H−1:**

* `0x41178b`, `0x41187e`
* `0x44be4c`, `0x44bf07`, `0x44c2fa`, `0x44c45d`, `0x44c86f`, `0x44ca78`, `0x44cd78`, `0x44cf2c`
* `0x44d1bd`, `0x44d1c5`
* `0x45210d`, `0x45275e`, `0x4527d3`, `0x45289a`, `0x4529bc`
* `0x4553df`, `0x455534`, `0x455581`, `0x455589`, `0x455604`, `0x45560c`, `0x455619`, `0x455621`
* `0x455c89`, `0x455e7e`, `0x455f07`
* `0x456321`, `0x45644d`, `0x45654f`

### 5.11 Constantes derivadas (bordas, cursor, setas)

Valores calculados a partir de 640/480 que o compilador gravou já calculados:

| Endereços | Original | Novo |
|---|---|---|
| `0x4553c9`, `0x455c7b` / `0x4553e7`, `0x455c91` | 640 / 480 | W / H |
| `0x455dc4` / `0x455dd8` | 635 / 475 | W−5 / H−5 |
| `0x455e26` / `0x455e3a` | 632 / 473 | W−8 / H−7 |
| `0x455ef7` / `0x455f12` | 626 / 466 | W−14 / H−14 |
| `0x456311`, `0x452545`, `0x45257b` / `0x45632d`, `0x452576`, `0x4525a3` | 608 / 448 | W−32 / H−32 |
| `0x45643d`, `0x45653f` / `0x456458`, `0x45655a` | 576 / 416 | W−64 / H−64 |

As zonas de 32 px servem para detectar se o rato está na margem (scroll) e para posicionar a seta
correspondente. As de 64 px são sprites grandes junto à borda.

### 5.12 Rectângulo de selecção (função `0x450000`): `638 → W−2`, `478 → H−2`

`0x45005d`, `0x450067`, `0x45007a`, `0x450086`, `0x45009e`, `0x4500aa`, `0x4500bb`, `0x4500c7`.

O rectângulo é desenhado linha a linha e cada canto é limitado a 638/478 (1 px de margem).
Sem esta correcção, o rectângulo "colapsava" quando se arrastava para lá dos 640×480. Foi o primeiro
bug que reportaste.

### 5.13 Rato preso durante o arrasto (bloco `0x44de93`): `638 → W−2`, `478 → H−2`

`0x44deb4`, `0x44dec0`, `0x44decb`, `0x44df6f`, `0x44df77`, `0x44df7d`.

Enquanto se arrasta uma selecção, o jogo limita a posição do rato e faz `SetCursorPos` para o manter
dentro do ecrã. Com os valores originais, o rato ficava preso no canto 640×480 durante o arrasto.

---

## 6. O que ficou de propósito por alterar

| Endereço | O que é | Porque não se alterou |
|---|---|---|
| `0x41dc43` / `0x41dc48` | `SetDisplayMode(640,480)` no arranque | O jogo **arranca** em 640×480. A troca é feita dinamicamente só na batalha |
| `0x441014` | Mapa estratégico | A arte é 640×480 fixa; esticá-la não traz nada |
| zona `0x44eed8`–`0x44f13a` | Outro ecrã de 640×480 (ecrãs de fim / resumo) | Arte fixa |
| `0x45149d`, `0x414db0`, `0x45e3d0` | Constantes 640/480 de ecrãs que não são da batalha | Alterá-las desalinhava esses ecrãs |
| Vídeos (estado 4) | — | Correm a 640×480. O cnc-ddraw escala-os para 4:3 |

---

## 7. Limites das resoluções

* **W−160 e H múltiplos de 40.** Exemplos válidos: 1280×720, 1600×880, 1920×1080, 2560×1440, 3440×1440.
  Para 1600×900 usa 1600×880. O patcher sugere o tamanho válido mais próximo.
* **Mínimo** 640×480.
* **Máximo** 4560 de largura e 4400 de altura. Em `0x44fe22` (minimapa) a instrução usa um imediato de
  8 bits com sinal: 17+V tem de ser ≤ 127, logo V ≤ 110. O patcher recusa valores que não caibam
  ("Resolucao demasiado grande") em vez de os escrever errados.
* **O exe tem de ser o original.** Para mudar de resolução, aplica o patch a uma cópia **original**,
  não a um exe que já tenha patch.
* O `ddraw.ini` (cnc-ddraw) deve ter `width`/`height` iguais ao tamanho da janela que queres. Com
  `maintas=true`, os ecrãs 640×480 aparecem escalados sem deformar.

---

## 8. Processo de raciocínio e depuração

1. **Encontrar a máquina de estados e as superfícies.** A partir das importações (`DirectDrawCreate`)
   cheguei à inicialização (`0x41dc..`). Daí saem as globais `0x5ea72c/750/754/75c` e a chamada a
   `SetDisplayMode(640,480,8)`. O dispatcher `0x415e86` é o sítio onde o estado `0x5e9ca8` é lido em
   cada frame, por isso foi escolhido para o gancho.
2. **Porquê mudar o modo só na batalha?** Mudar tudo para W×H obrigava a reposicionar menus, conselho,
   mapa estratégico e vídeos, que são arte fixa. A troca dinâmica reaproveita o código de inicialização
   do jogo (as mesmas flags de superfície e a mesma função de cache `0x41b530`). O risco é muito menor.
3. **Caçar constantes.** Procurei no código todas as instruções com imediatos 639, 479, 640, 480, 600,
   440, 116, 638, 478, 11, 12, 6 e 0x1d, e analisei **cada ocorrência** no contexto. Muitas não têm
   nada a ver com o ecrã (por exemplo, 12 meses ou 12 condados). Só foram incluídas as que fazem parte
   da lógica da vista da batalha. Para cada uma, o patcher guarda os bytes esperados: se a instrução
   não for exactamente a esperada, recusa-se a escrever.
4. **Testar em Wine.** Usei Wine com um ecrã virtual (Xvfb). Corri batalhas a 1280×720, 1920×1080,
   2560×1440 e 3440×1440, tirei capturas de ecrã e li a memória do processo para confirmar o scroll,
   o modo actual e os contadores da `.hires`.
   Para os testes usei dois patches **só de teste**, que **não** fazem parte do patcher:
   * saltar a verificação do CD (`0x41d5a0`);
   * desligar o som (`0x4241a6`), porque o ambiente de teste não tem placa de som e o DirectSound
     nulo fazia crashar as batotas que tocam sons.
5. **Bugs encontrados pelo caminho:**
   * **Rectângulo de selecção cortado.** Faltavam os limites 638/478 na função `0x450000` e no bloco
     de arrasto `0x44de93`. Repara que são 638/478, e não 639/479, por isso a primeira busca não os
     tinha apanhado.
   * **Réplicas do cursor no canto inferior esquerdo.** Só aparecem com o rato **encostado ao canto**
     (scroll pela margem), porque é aí que o cursor/seta é desenhado na faixa que ninguém limpa.
     Primeiro reproduzi o bug sem a correcção e depois confirmei que desapareceu com o FRAME_CODE.
   * **Sobreposição de código na `.hires`.** O PAUSEKEY começava dentro do FRAME_CODE. Passou para
     `0x7a51f0` e as mini-caves passaram para `0x7a5240`.
   * **Exe já com patch.** Dava um erro técnico (AssertionError). Agora mostra uma mensagem clara.

---

## 9. Formato dos saves (referência do editor)

Os saves (`Saves\Save1.0`, …) são **gzip**: o exe inclui a zlib 1.0.4. A rotina de carregamento em
`0x416230` descomprime para `SaveGame.tmp` e lê os campos por ordem com `ReadFile`.

Estrutura (descomprimida):

```
Cabeçalho                      205708 bytes
Para cada um dos 12 condados:
    unidades   × 400 bytes
    edifícios  × 10192 bytes
    12 bytes finais
Estado da batalha               164 bytes
```

Campos do cabeçalho (inteiros de 32 bits, little-endian):

| Offset | Campo | Notas |
|---|---|---|
| 0 | Tecnologia aço (1–5) | = global `0x46b7d8` (STRONGERSTEEL) |
| 4 | Tecnologia tijolo (1–4) | = global `0x46b7dc` (BETTERBRICKS) |
| 8 / 12 | Ano / semana | |
| 36 / 44 / 52 / 60 | Ouro / madeira / comida / população | Editáveis |
| 40 / 48 / 56 / 64 | Rendimentos semanais | |
| 68 | Exército | |
| 124 | 12× unidades por condado (todas) | `0x5e8700` |
| 172 | 12× unidades tuas por condado | `0x5e8730` |
| 268 | 12× edifícios por condado | `0x58fc38` |
| 203316 | 12× dono do condado (0 = teu) | `0x48ea70` |
| 204276 / 204324 / 204372 / 204420 | 12× produção ouro / madeira / comida / população | |

Ordem dos condados: Braila, Brasov, Cuerta, Fagaras, Giurgiu, Hirsova, Pitesti, Rasova, Sibiu, Snagov,
Tirgoviste, Ostrov.

Registo de unidade (400 bytes):

| Offset | Campo |
|---|---|
| +8 | Experiência |
| +0x2c / +0x30 | Posição |
| +0x134 | id |
| +0x188 | Tipo |
| +0x18c | Estado (5 = morta) |

O editor confirma que o tamanho total bate com esta fórmula **antes** de alterar alguma coisa e faz um
`.bak` na primeira gravação.

---

## 10. Códigos de batota por dentro

Escreve-se o código **com o jogo em pausa** (Pause, F9 ou F11), dentro da batalha.

Como funciona:

* O WndProc envia as letras A–Z para o buffer `0x5ea5e0` (comprimento em +0x64), através de
  `0x4145a0` → `0x414540`.
* Qualquer outra tecla limpa o buffer.
* A tabela de códigos é montada por `0x414240`: nomes em `0x58f788 + k*0x64`, funções em `0x58f758 + 4k`.
* A comparação (`0x414490`) aceita prefixos quando os comprimentos diferem.

Se um código não "pegar", carrega em Espaço para limpar o buffer e escreve-o de novo. Cada código
activado faz uma pausa de cerca de 1 s.

| Código | Função | Efeito |
|---|---|---|
| SKILLCOMESBYAGE | `0x413970` | Experiência máxima (unidade+8 = 20) |
| ARTILLERYCOMESINHANDY | `0x413a30` | Converte certas unidades (tipos 3/5/6) em artilharia (tipo 7) |
| LETTHEREBELIGHT | `0x413b30` | Remove o nevoeiro (mapa `0x756450`) |
| SHATTERTHEFOG | `0x413ea0` | Visão máxima (tabela `0x492568` = 7) |
| ARMAGEDDON | `0x413bf0` | 666 de dano a todos os inimigos: ganha a batalha |
| NIGHTOFTHELIVINGDEAD | `0x413cd0` | Ressuscita as tuas unidades mortas |
| KAMIKAZE | `0x413dc0` | Mata as **tuas** unidades (excepto com IAMIMMORTAL) |
| IAMIMMORTAL | `0x413f40` | Põe `0x7a1470` = 1; só protege do KAMIKAZE |
| TIMEISOFESSENCE | `0x413fd0` | Velocidade máxima (tabela `0x4924d8` = 4) |
| STRONGERSTEEL | `0x414200` | Aço +1 (máx. 5): desbloqueia unidades |
| BETTERBRICKS | `0x414220` | Tijolo +1 (máx. 4): desbloqueia unidades |
| PERSIMONSSON | `0x414070` | Easter egg (texto) |

---

## 11. Se algo correr mal

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| Patcher diz "nao e o Dracula.exe original (ou ja tem o patch)" | Exe já tem patch, ou é outra versão | Usa uma cópia original (confirma o SHA-256 da §1) |
| Patcher recusa a resolução | W−160 ou H não é múltiplo de 40, ou excede o máximo | Usa a resolução sugerida |
| Batalha aparece pequena, num canto, ou desfocada | `ddraw.ini` com tamanho diferente de W×H | Põe `width`/`height` do `ddraw.ini` iguais aos do patch |
| Ecrã preto ao entrar na batalha | A troca de modo falhou (o wrapper DirectDraw recusou o modo) | Confirma que o cnc-ddraw está activo (`ddraw.dll` na pasta do jogo). Com um debugger, lê os HRESULTs em `0x7a5f04` (SetDisplayMode) e `0x7a5f08` (CreateSurface): 0 = OK |
| Selecção ou cursor limitados a 640×480 | Exe antigo (anterior às correcções) | Usa os exes / o patcher actuais |
| Réplicas do cursor no canto inferior esquerdo | Exe antigo, sem FRAME_CODE | Idem |
| Scroll passa do fim do mapa / lixo nas bordas | Um limite 116 que escapou | Anota o sítio (minimapa, setas, margem) e procura na §5.2/5.3 |
| Uma batota não funciona | Letras soltas no buffer | Pausa, Espaço, escreve o código, espera 1 s |
| Save não abre no editor | Estrutura diferente da esperada | O editor não mexe nele de propósito; o original fica intacto |
| Quero desfazer tudo | — | Repõe o `Dracula.exe` original (o patcher nunca altera o ficheiro de entrada: grava sempre noutro ficheiro, `patch_dracula.py original.exe novo.exe W H`) |

Para comparar dois exes, este comando lista os bytes diferentes (um por linha: offset, valor antigo,
valor novo, em octal). Os offsets mais altos correspondem à secção `.hires`, acrescentada no fim:

```bash
cmp -l Dracula_original.exe Dracula_1920x1080.exe | head -50
```
