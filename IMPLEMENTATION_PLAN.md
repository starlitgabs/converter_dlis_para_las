# Plano de Implementação: Conversor DLIS para LAS (`.dlis` $\rightarrow$ `.las`)

Este plano descreve a arquitetura e o passo a passo para criar um script Python robusto que converte todos os arquivos `.dlis` presentes no diretório do projeto para o formato padrão `.las` (LAS 2.0), salvando os resultados em `./las_output/`.

---

## 1. Contexto e Escopo

Na pasta raiz do projeto (`c:/Users/Gabs/OneDrive/Facul/Facul/Python/Antigravity`), encontram-se 4 arquivos `.dlis`:
- [2AA__0001__SP_2AA__0001__SP.dlis](file:///c:/Users/Gabs/OneDrive/Facul/Facul/Python/Antigravity/2AA__0001__SP_2AA__0001__SP.dlis) (~3.1 MB)
- [2AR__0001__SP_2AR__0001__SP.dlis](file:///c:/Users/Gabs/OneDrive/Facul/Facul/Python/Antigravity/2AR__0001__SP_2AR__0001__SP.dlis) (~6.6 MB)
- [2LA__0001__SP_2LA__0001__SP.dlis](file:///c:/Users/Gabs/OneDrive/Facul/Facul/Python/Antigravity/2LA__0001__SP_2LA__0001__SP.dlis) (~7.5 MB)
- [2LI__0001__SP_2LI__0001__SP.dlis](file:///c:/Users/Gabs/OneDrive/Facul/Facul/Python/Antigravity/2LI__0001__SP_2LI__0001__SP.dlis) (~6.2 MB)

### Decisões de Projeto Alinhadas:
1. **Granularidade de Exportação**: Cada par *Logical File (LF)* e *Frame* dentro de um arquivo `.dlis` gerará um arquivo `.las` independente (ou simplificado caso haja apenas 1 LF e 1 Frame, mantendo sufixos claros como `<nome_base>_LF<idx>_<frame_name>.las`).
2. **Filtragem de Canais (1D vs Multidimensionais)**: Como o padrão LAS 2.0 suporta apenas séries unidimensionais por profundidade/tempo, curvas multidimensionais (arrays/imagens acústicas, ressonância, etc.) ou canais de texto não-numéricos serão ignorados na exportação de curvas, com registro detalhado no log do console.
3. **Diretório de Saída**: Os arquivos convertidos serão salvos na subpasta `./las_output/`.

---

## 2. Dependências e Ambiente

Utilizaremos as duas bibliotecas padrão da indústria geofísica/petrofísica em Python:
- **`dlisio`** (Equinor): Leitura rápida e estruturada de arquivos físicos e lógicos DLIS (RP66 v1). Possui *wheels* pré-compilados compatíveis com a sua instalação atual (`Python 3.14.7` Windows 64-bit).
- **`lasio`**: Construção e formatação de arquivos LAS 2.0 (seções `~Version`, `~Well`, `~Curve`, `~Parameter`, `~ASCII`).
- **`numpy`**: Manipulação dos arrays estruturados retornados por `frame.curves()` e substituição de valores nulos em dupla precisão (`float64`).
- **`pint`**: Biblioteca oficial de manipulação de grandezas físicas e conversão de unidades em Python, garantindo conversão exata de pés para metros ($1\text{ ft} = 0.3048\text{ m}$).
- **`questionary`**: Biblioteca de interface de linha de comando (CLI) interativa para criar menus e caixas de seleção (*checkboxes*) navegáveis com setas do teclado (`↑`/`↓`), `Espaço` e `Enter`.

### Arquivos de Ambiente a Criar:
- `requirements.txt`: Listando `dlisio`, `lasio`, `numpy`, `pint` e `questionary`.

---

## 3. Fluxo de Funcionamento do Script (`converter_dlis_para_las.py`)

```mermaid
flowchart TD
    A["Início: Escaneia pasta por *.dlis"] --> B["Cria pasta ./las_output/"]
    B --> C["Abre arquivo com dlisio.dlis.load()"]
    C --> D["Itera sobre cada Logical File (LF)"]
    D --> E["Extrai Metadados do Poço (Origin / Well Header)"]
    E --> F["Itera sobre cada Frame do LF"]
    F --> G["Lê curvas: frame.curves()"]
    G --> H["Identifica canal de índice (Profundidade/Tempo) na 1ª coluna"]
    H --> I{"Analisa dimensão de cada Canal"}
    I -- "1D Numérico" --> J["Normaliza NaNs/Nulls para -999.25 e adiciona ao LAS"]
    I -- "Multidimensional (>1D) ou String" --> K["Ignora canal e emite [AVISO] no Log"]
    J --> L["Popula cabeçalho ~Well (STRT, STOP, STEP, WELL, COMP, FLD, etc.)"]
    L --> M["Salva arquivo em ./las_output/<base>_LF<n>_<frame>.las"]
```

---

## 4. Detalhamento Técnico das Etapas no Código

### 4.1. Extração de Metadados (`~Well` e `~Parameter`)
- A partir do objeto `Origin` de cada `LogicalFile` (`lf.origins`), o script buscará informações como:
  - `WELL` (`origin.well_name`)
  - `COMP` (`origin.company`)
  - `FLD` (`origin.field_name`)
  - `SRVC` (`origin.producer_name`)
  - `DATE` (formatada a partir de `origin.creation_time`)
  - `UWI` / `API` (`origin.well_id`)
- Cálculo automático de `STRT` (início), `STOP` (fim) e `STEP` (passo médio ou constante) a partir do vetor do canal de índice (`frame.index`).

### 4.2. Tratamento de Curvas e Valores Nulos (`NULL`)
- Quando `frame.curves()` é chamado no `dlisio`, ele retorna um *structured numpy array* onde o primeiro campo é `FRAMENO` e os demais são os mnemônicos dos canais (o primeiro canal sendo sempre o índice do frame, geralmente `DEPT`, `DEPTH` ou `TDEP`).
- **Curvas 1D vs 2D**:
  - Verificaremos ` channel_data.ndim == 1` e se o `dtype` é numérico (`np.issubdtype(dtype, np.number)`).
  - Caso `ndim > 1`, o script registrará:
    `[AVISO] Canal '<nome>' ignorado (dimensão: <shape> - não suportado no LAS 2.0)`.
- **Colisão de Mnemônicos**:
  - Em alguns arquivos DLIS, dois canais no mesmo frame podem compartilhar o mesmo nome. O `dlisio` permite acessá-los ou usar `channel.name` com sufixo se necessário, e o `lasio` lida com duplicatas, mas garantiremos acesso seguro via atributos ou índice do array estruturado.
- **Padronização de Nulos**:
  - Valores ausentes no DLIS (frequentemente `-999.25`, `-9999`, ou `NaN`) serão convertidos de forma consistente para `np.nan` ou `-999.25` (padrão `NULL` do `lasio`) para evitar distorções na seção `~ASCII`.

### 4.3. Nomenclatura de Saída, Subpastas por Poço e Relatório Final
- **Extração do Prefixo Curto do Poço (`extrair_prefixo_poco`)**:
  - A partir do nome do arquivo `.dlis` (ex: `2AA__0001__SP_2AA__0001__SP.dlis`), extrai a primeira parte antes de `_` (ex: `2AA`, `2AR`, `2LA`, `2LI`).
- **Estrutura de Diretórios**:
  - Cada arquivo `.dlis` terá sua própria subpasta dedicada dentro de `./las_output/<prefixo>/`:
    - `./las_output/2AA/`
    - `./las_output/2AR/`
    - `./las_output/2LA/`
    - `./las_output/2LI/`
  - Os arquivos `.las` antigos que estavam soltos diretamente na raiz de `./las_output/` serão removidos para manter a pasta limpa.
- **Nome dos Arquivos `.las`**:
  - Formato limpo mantendo o prefixo do poço: `<prefixo>_LF<indice:02d>_<nome_do_frame>.las` (ex: `2AA_LF00_0_1_IEL_BOREHOLE-DEPTH_1_.20_M.las`).
- Ao final da execução, o script exibirá um resumo claro no terminal agrupado por subpasta/poço.

### 4.4. Conversão de Unidade de Profundidade (Pés $\rightarrow$ Metros) com Máxima Exatidão
Nos arquivos dos poços `2AR` e `2LA`, o canal indexador de profundidade (`BOREHOLE-DEPTH`) está registrado originalmente em pés (`ft`, com passo de `0.50 ft`). Para padronizar todos os arquivos `.las` em **metros (`m`)**:
1. **Detecção Automática da Unidade de Profundidade**:
   - O script inspecionará a unidade do canal de índice (`index_channel.units`).
   - Caso a unidade corresponda a pés (`'ft'`, `'f'`, `'feet'`, `'foot'`), ou caso a unidade esteja ausente mas o nome do frame indique amostragem em pés (ex.: `/.50/F`), a conversão será acionada.
2. **Conversão com Biblioteca `pint` e Precisão `float64` (IEEE 754)**:
   - Utilizaremos `pint.UnitRegistry()` para converter o vetor `numpy.ndarray` em precisão dupla (`np.float64`):
     $$\text{profundidade\_m} = (\text{profundidade\_ft} \times \text{ureg.foot}).\text{to}(\text{ureg.meter}).\text{magnitude}$$
   - Caso `pint` não esteja disponível no ambiente, o script possui fallback para o fator internacional exato definido pelo NIST/SI (`EXACT_FT_TO_M = 0.3048` em `np.float64`).
3. **Atualização de Metadados e Formatação de Alta Precisão no LAS**:
   - A unidade da curva `DEPT` e dos cabeçalhos `STRT`, `STOP` e `STEP` na seção `~Well` será atualizada para `'m'` (ex.: passo de `0.5 ft` passa a ser exatamente `0.1524 m`).
   - A descrição da curva `DEPT` indicará que houve conversão (ex.: `Index Channel (INDEX3714) [Convertido de ft para m]`).
   - No `las.write(..., fmt='%.6f')` (ou formatação específica), garantiremos casas decimais suficientes para não truncar o passo de `0.1524 m` (que exige pelo menos 4 casas decimais exatas).

### 4.5. Interface Interativa no Terminal (Menu e Checkboxes)
Para tornar a experiência interativa e expansível para futuras funcionalidades:
1. **Menu Principal (`exibir_menu_principal`)**:
   - Exibe o cabeçalho do sistema e a opção:
     `[1] Converter de DLIS para LAS`
   - Aguarda o usuário digitar `1` e pressionar `Enter` (`input("Escolha uma opção: ")`). Caso digite um valor inválido, informa e solicita novamente (ou permite sair com `q`/`0` caso deseje cancelar).
2. **Caixas de Seleção de Arquivos `.dlis` (`selecionar_arquivos_dlis`)**:
   - Após selecionar `1` + `Enter`, o script escaneia a própria pasta onde se encontra (`Path(__file__).resolve().parent`) em busca de todos os arquivos `*.dlis`.
   - Exibe uma lista de **caixas de seleção interativas (`questionary.checkbox`)** onde o usuário navega com as setas (`↑`/`↓`), marca/desmarca com `Espaço` e confirma com `Enter`:
     - **1ª Opção**: `[Converter todos os arquivos]` (retorna um identificador especial `"__ALL__"`).
     - **Demais Opções**: Cada arquivo `.dlis` encontrado na pasta (ex.: `2AA__0001__SP_2AA__0001__SP.dlis`, `2AR__0001__SP_2AR__0001__SP.dlis`, etc.).
   - **Lógica de Seleção**:
     - Se a 1ª opção (`Converter todos os arquivos`) estiver marcada, o script seleciona automaticamente todos os arquivos `.dlis` da pasta (mesmo que outros tenham sido marcados ou não).
     - Caso contrário, processa apenas os arquivos específicos marcados pelo usuário.
     - Se nenhum arquivo for marcado ao pressionar `Enter`, exibe um aviso amigável e pergunta novamente.

### 4.6. Portabilidade Multi-Computador (OneDrive), Auto-Verificação de Dependências e Prevenção de Fechamento Abrupto
Como o diretório do projeto é sincronizado via OneDrive entre diferentes máquinas (`Gabs` e `Gabriel`), os arquivos `.py` e `requirements.txt` são sincronizados, mas os pacotes instalados no ambiente local do Python (`site-packages` em `AppData\Local\Programs\Python`) não são transferidos entre computadores. Isso ocasionava o erro `ModuleNotFoundError: No module named 'questionary'` (e ausência do `pint`), fazendo a janela do terminal abrir e fechar imediatamente ao executar o script.

Para resolver definitivamente esse problema em qualquer computador:
1. **Verificação e Auto-Instalação de Dependências (`garantir_dependencias`)**:
   - Antes de importar bibliotecas externas (`numpy`, `lasio`, `dlisio`, `questionary`, `pint`), o script verifica a presença de cada módulo via `importlib.util.find_spec`.
   - Caso algum pacote esteja ausente na máquina atual, o script executa automaticamente `python -m pip install <pacote>` usando o próprio interpretador ativo (`sys.executable`).
   - Se a instalação automática falhar (ex.: sem conexão à internet), o script exibe uma mensagem clara no console e aguarda o usuário pressionar `Enter` antes de encerrar, impedindo que a janela feche sozinha.
2. **Proteção contra Fechamento Abrupto da Janela (`__main__`)**:
   - O ponto de entrada principal (`if __name__ == "__main__":`) é protegido por um bloco `try...except Exception` que captura qualquer erro inesperado, imprime o diagnóstico completo e aguarda `input("\nPressione ENTER para sair...")`.
   - Ao final da conversão, o script também aguarda confirmação do usuário (`input("\nPressione ENTER para encerrar...")`), garantindo que o resumo final possa ser lido mesmo quando executado via duplo clique no Windows Explorer.

### 4.7. Opção `[2] Unificar arquivos LAS` (Merge com Interpolação Estilo WellCAD e Formatação Customizável)

O menu principal exibe duas opções:
- `[1] Converter de DLIS para LAS`
- `[2] Unificar arquivos LAS`

Quando o usuário selecionar a opção `2` e pressionar `Enter`, o script conduzirá um fluxo interativo em 4 etapas:

#### Etapa 1: Escopo de Seleção dos Arquivos `.las` (`selecionar_escopo_unificacao`)
O usuário escolhe como deseja selecionar os arquivos `.las` dentro de `./las_output/`:
1. **Unificar uma subpasta de um poço específico**: Lista as subpastas existentes (`2AA`, `2AR`, `2LA`, `2LI`) para o usuário selecionar qual poço deseja unificar (podendo unificar todos os arquivos dela ou escolher via checkboxes).
2. **Selecionar arquivos `.las` manualmente (Checkboxes)**: Lista todos os arquivos `.las` disponíveis (com a 1ª opção sendo `"Unificar todos os arquivos"`).
3. **Unificar todas as subpastas (1 arquivo unificado por poço)**: Processa cada subpasta separadamente gerando `2AA_UNIFICADO.las`, `2AR_UNIFICADO.las`, etc.

#### Etapa 2: Regra de Agrupamento de Colunas (`escolher_regra_colunas`)
O usuário escolhe no menu interativo qual critério define que duas colunas pertencem ao mesmo dado:
- **Opção 1 — Nome Estritamente Igual**: Unifica apenas colunas cujo mnemônico seja 100% idêntico entre os arquivos (ex.: `ILD` do Arquivo 1 com `ILD` do Arquivo 2; mantém `CALI` e `CALI_1` separadas).
- **Opção 2 — Nome Base + Sufixo Numérico**: Agrupa colunas que tenham o mesmo nome base seguido de `_\d+` ou `#\d+` (ex.: `CALI`, `CALI_1`, `CALI_2` ou `DT`, `DT_1`, `DT_2`), unificando-as em uma única coluna com o nome da primeira (ex.: `CALI`, `DT`).

#### Etapa 3: Lógica de Interpolação Estilo WellCAD (`escolher_modo_gaps` e `mesclar_curvas_wellcad`)
Em vez de abortar ao encontrar sobreposição de intervalos válidos entre duas corridas da mesma curva, o script aplica **automaticamente** a lógica de fusão e interpolação do **WellCAD**, exibindo detalhadamente no log onde ocorreu a interpolação, e **retornando erro apenas em última instância** (ex.: arquivos corrompidos, vetores de profundidade inválidos/não-monotônicos ou ausência total de pontos numéricos):

1. **Reamostragem para a Grade Comum (`np.interp`)**:
   - Caso um segmento possua amostragem ligeiramente deslocada da malha principal, seus valores válidos dentro do seu domínio $[D_{\text{ini}}^{(k)}, D_{\text{fim}}^{(k)}]$ são interpolados linearmente sobre a grade de profundidade unificada.
2. **Resolução Automática de Sobreposição (*WellCAD Overlap Interpolate / Linear Blending*)**:
   - Quando o segmento anterior $A$ ($[D_{\text{ini}}^A, D_{\text{fim}}^A]$) e o segmento seguinte $B$ ($[D_{\text{ini}}^B, D_{\text{fim}}^B]$) possuem uma zona de sobreposição $[D_{\text{over\_ini}}, D_{\text{over\_fim}}]$ (onde $D_{\text{over\_ini}} = \max(D_{\text{ini}}^A, D_{\text{ini}}^B)$ e $D_{\text{over\_fim}} = \min(D_{\text{fim}}^A, D_{\text{fim}}^B)$):
   - Nos pontos onde apenas $A$ ou apenas $B$ possuem dado válido, utiliza-se o valor válido disponível.
   - Nos pontos de profundidade $d \in [D_{\text{over\_ini}}, D_{\text{over\_fim}}]$ onde **ambos** possuem valores válidos ($V_A(d)$ e $V_B(d)$), aplica-se a transição linear ponderada (*WellCAD Interpolate Splice*) para suavizar saltos entre corridas:
     $$w(d) = \frac{d - D_{\text{over\_ini}}}{D_{\text{over\_fim}} - D_{\text{over\_ini}}}, \quad V_{\text{final}}(d) = (1 - w(d)) \cdot V_A(d) + w(d) \cdot V_B(d)$$
     *(Caso a sobreposição ocorra em um único ponto exato onde $D_{\text{over\_ini}} = D_{\text{over\_fim}}$, utiliza-se a média aritmética $w = 0.5$, equivalente ao modo Average do WellCAD).*
   - O log registra: `[WELLCAD INTERPOLATE] Curva '<nome>': sobreposição em [D_ini .. D_fim m] suavizada por interpolação linear ponderada entre '<arq1>' e '<arq2>'`.
3. **Escolha Interativa para Tratamento de *Gaps* (Espaços Vazios entre Corridas)**:
   O usuário escolhe como tratar intervalos sem leitura entre o fim de uma corrida e o início da próxima (ex.: corrida 1 termina em `1190.2 m` e corrida 2 começa em `1192.2 m`):
   - **Opção 1 — Preencher *gaps* por interpolação linear (como o *Log Editor* do WellCAD)**: Interpola linearmente ponto-a-ponto os espaços vazios internos entre o fim de um segmento válido e o início do próximo segmento válido da mesma curva, gerando um perfil contínuo sem buracos entre corridas.
   - **Opção 2 — Interpolar apenas as zonas de *overlap* e manter os *gaps* vazios como `NULL` (`-999`)**: Aplica a interpolação WellCAD somente onde houver sobreposição e preserva valores `NULL` onde nenhuma ferramenta registrou dados.

#### Etapa 4: Escolha do Formato do Arquivo LAS Unificado (`escolher_formato_saida_las`)
O usuário escolhe o estilo de formatação do arquivo `.las` final:
- **Opção 1 — Formato do Exemplo (`WRAP = YES`, `NULL = -999.000`, `STRT = 0.000000`)**:
  - Grade de profundidade contínua iniciando em `0.000000 m` até a profundidade máxima (`STOP`), respeitando o passo regular (`STEP`, ex.: `0.152400 m` ou `0.200000 m`).
  - Cabeçalhos formatados com separadores `#------------------------------------------------------------`, seções `~VERSION INFORMATION`, `~WELL INFORMATION`, `~CURVE INFORMATION`, `~PARAMETER INFORMATION`, `~OTHER` e `~A`.
  - `WRAP. YES :MULTIPLE LINES PER DEPTH STEP` com a profundidade isolada em uma linha e os valores das curvas quebrados em blocos de 5 colunas por linha (`-999.000` para valores nulos).
- **Opção 2 — Formato Padrão `lasio` (`WRAP = NO`)**:
  - Uma linha por passo de profundidade (`WRAP. NO`), `NULL = -9999.25`, iniciando na menor profundidade amostrada real, gravado diretamente pelo `lasio`.

### 4.8. Opção `[3] Transformar LAS para CSV` (Exportação Tabular no Padrão `exemplo_csv.csv`)

O menu principal passará a exibir três opções:
- `[1] Converter de DLIS para LAS`
- `[2] Unificar arquivos LAS`
- `[3] Transformar LAS para CSV`

Quando o usuário selecionar a opção `3` e pressionar `Enter`, o script executará o seguinte fluxo:

#### Etapa 1: Seleção do Poço ou de Todos os Poços (`fluxo_transformar_las_para_csv`)
O usuário escolhe no menu interativo (`questionary.select`) como deseja selecionar o(s) arquivo(s) `.las` unificado(s):
1. **Selecionar o arquivo `.las` unificado de uma subpasta de poço específica**:
   - Lista todas as subpastas de poços disponíveis em `./las_output/` (ex.: `2AA`, `2AR`, `2LA`, `2LI`), indicando visualmente se o arquivo `<POCO>_UNIFICADO.las` já existe naquela subpasta ou se ainda precisa ser gerado.
   - O usuário seleciona a subpasta desejada.
2. **Selecionar todos os arquivos `.las` unificados de todas as pastas de poço**:
   - Busca os arquivos `<POCO>_UNIFICADO.las` em todas as subpastas de `./las_output/` e lista todos eles no terminal para o usuário.

#### Etapa 2: Verificação e Geração Automática de `*_UNIFICADO.las` Faltantes
- Caso a subpasta escolhida (ou alguma das subpastas, ao selecionar todas) ainda **não possua** o arquivo `<POCO>_UNIFICADO.las` (ex.: `2AA` ou `2LI`):
  - O script avisa claramente quais poços ainda não possuem o arquivo unificado.
  - Pergunta ao usuário (`questionary.confirm`) se deseja unificá-los automaticamente na hora antes de gerar o `.csv`.
  - Se o usuário aceitar, solicita as preferências de unificação (regra de colunas, tratamento de *gaps* e formato LAS) e chama `unificar_conjunto_arquivos_las()` para criar o(s) `<POCO>_UNIFICADO.las` faltante(s).
  - Se o usuário optar por não unificar na hora, processa os arquivos `*_UNIFICADO.las` já existentes (ou retorna ao menu caso nenhum exista).

#### Etapa 3: Transformação do `.las` Unificado para `.csv` (`converter_las_para_csv`)
Para cada arquivo `<POCO>_UNIFICADO.las` selecionado, o script lê o arquivo via `lasio.read()` e gera `./csv_output/<POCO>_UNIFICADO.csv` seguindo **exatamente** o modelo de [exemplo_csv.csv](file:///c:/Users/Gabriel/OneDrive/Facul/Facul/Python/Antigravity/exemplo_csv.csv):
1. **Diretório de Saída Dedicado (`./csv_output/`)**:
   - Cria automaticamente a pasta `./csv_output/` na raiz do projeto e salva os arquivos como `./csv_output/<POCO>_UNIFICADO.csv` (ex.: `./csv_output/2AA_UNIFICADO.csv`, `./csv_output/2AR_UNIFICADO.csv`).
2. **Filtragem Exclusiva de Colunas de Logs + Profundidade na 1ª Coluna**:
   - **1ª Coluna (Profundidade)**: Sempre mantida como a primeira coluna do arquivo, com o nome de cabeçalho `Depth` e unidade `m`.
   - **Demais Colunas (Logs)**: Inclui somente as curvas de perfis geofísicos presentes no arquivo `.las` (ex.: `DT`, `GR`, `RHOB`, `CALI`, `NPHI`, `DRHO`, `ILD`, `SN`, `SP`, `ITT`, `CILD`, etc.), ignorando eventuais canais auxiliares de índice ou preenchimento (`DEPT`, `INDEX*`, `DUMM*`, `FRAMENO`).
3. **Formatação Idêntica ao `exemplo_csv.csv` (Largura Fixa de 10 Caracteres por Coluna)**:
   - **Linha 1 (Nomes das Colunas)**: Cada nome de coluna alinhado à direita em 10 caracteres e separado por vírgula (`f"{nome:>10}"`), iniciando com `     Depth`.
   - **Linha 2 (Unidades das Colunas)**: Unidade de cada curva alinhada à direita em 10 caracteres (`f"{unidade:>10}"`), iniciando com `         m` para a profundidade e mantendo 10 espaços em branco (`          `) quando a curva não possuir unidade definida.
   - **Linhas 3 em diante (Valores Numéricos dos Logs)**:
     - Valores ausentes/nulos no `.las` (`NaN`, `-999.0`, `-999.25`, `-9999.25`) são padronizados para `   -999.25` (`f"{-999.25:>10.2f}"`).
     - A coluna `Depth` é formatada alinhada em 10 caracteres preservando a precisão do passo do poço (`f"{d:>10.2f}"` para passos de `0.20 m`/`0.01 m` ou `f"{d:>10.4f}"` para passos convertidos de pés como `0.1524 m`).
     - Os valores válidos dos logs são formatados alinhados à direita em 10 caracteres com até 6 dígitos significativos (`f"{val:.6g}"`), exatamente como em `exemplo_csv.csv` (ex.: `   213.843`, `   63.2718`, `   -49.437`).

---

## 5. Plano de Verificação e Testes

Após a sua aprovação deste planejamento, executaremos:
1. **Sincronização do `IMPLEMENTATION_PLAN.md`**: Manter o arquivo [IMPLEMENTATION_PLAN.md](file:///c:/Users/Gabriel/OneDrive/Facul/Facul/Python/Antigravity/IMPLEMENTATION_PLAN.md) na pasta do projeto atualizado 1:1 com este plano.
2. **Implementação da Opção `[3] Transformar LAS para CSV`**:
   - Atualizar [`exibir_menu_principal()`](file:///c:/Users/Gabriel/OneDrive/Facul/Facul/Python/Antigravity/converter_dlis_para_las.py#L960-L984) e [`main()`](file:///c:/Users/Gabriel/OneDrive/Facul/Facul/Python/Antigravity/converter_dlis_para_las.py#L986-L1005) em [converter_dlis_para_las.py](file:///c:/Users/Gabriel/OneDrive/Facul/Facul/Python/Antigravity/converter_dlis_para_las.py) para incluir a opção `3`.
   - Implementar as funções `converter_las_para_csv()` e `fluxo_transformar_las_para_csv()`.
3. **Testes e Validação dos Arquivos `.csv` Gerados**:
   - Testar a detecção de subpastas com e sem `*_UNIFICADO.las` (unificando automaticamente quando solicitado).
   - Converter os arquivos unificados para `./csv_output/<POCO>_UNIFICADO.csv` e inspecionar as primeiras linhas e linhas de dados válidos para confirmar que seguem exatamente o padrão de [exemplo_csv.csv](file:///c:/Users/Gabriel/OneDrive/Facul/Facul/Python/Antigravity/exemplo_csv.csv).
