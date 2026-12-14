# Arquitetura do Projeto: Conversor e Unificador Petrofísico (`DLIS` $\rightarrow$ `LAS 2.0` $\rightarrow$ `CSV`)

Este documento fornece o mapa arquitetural completo do projeto para que qualquer agente ou desenvolvedor possa compreendê-lo, mantê-lo e evoluí-lo a partir do zero.

---

## 1. Visão Geral e Propósito

O projeto é uma ferramenta CLI interativa em Python voltada para o processamento de perfis geofísicos de poços (*well logs*), implementando um pipeline completo em três estágios:

1. **Opção `[1]` — Conversão `DLIS` $\rightarrow$ `LAS 2.0`**: Lê arquivos binários no padrão RP66 v1 (`.dlis`), filtra frames auxiliares e curvas não-escalares, converte profundidades em pés (`ft`) para metros (`m`) com dupla precisão, extrai metadados de cabeçalho e exporta arquivos `.las` organizados por subpasta de poço.
2. **Opção `[2]` — Unificação de arquivos `LAS` (*Merge* estilo WellCAD)**: Combina múltiplos frames/corridas `.las` em uma malha contínua de profundidade, resolvendo sobreposições (*overlaps*) por interpolação linear ponderada e oferecendo preenchimento linear de *gaps* internos ou preservação de nulos.
3. **Opção `[3]` — Transformação `LAS` $\rightarrow$ `CSV`**: Converte os arquivos `.las` unificados em arquivos tabulares `.csv` de largura fixa alinhada à direita (`Depth` em metros na primeira coluna seguida das curvas de perfis geofísicos), salvando em `./csv_output/` (com geração automática do `.las` unificado caso esteja pendente).

---

## 2. Estrutura de Diretórios e Artefatos

A raiz do projeto corresponde dinamicamente ao diretório onde reside o script [converter_dlis_para_las.py](file:///c:/Users/Gabs/OneDrive/Facul/Facul/Python/Antigravity/converter_dlis_para_las.py) (`Path(__file__).resolve().parent`):

```text
Antigravity/
├── converter_dlis_para_las.py          # Script principal monolítico (1301 linhas) com CLI e 3 pipelines
├── requirements.txt                    # Dependências Python do projeto
├── IMPLEMENTATION_PLAN.md              # Histórico e plano técnico vivo (regra de sincronização 1:1)
├── architecture.md                     # Este documento de arquitetura
├── las_output/
├── csv_output/
└── __pycache__/
```

**Convenção de entradas e saídas em tempo de execução:**
- **Entradas (`.dlis`)**: Arquivos `*.dlis` posicionados na raiz do projeto são descobertos automaticamente pela Opção `[1]`.
- **`las_output/`**: Armazena os arquivos `.las` convertidos na Opção `[1]` e unificados na Opção `[2]`, particionados em subpastas por prefixo de poço (`las_output/<POCO>/<POCO>_LF<idx>_<frame>.las` e `las_output/<POCO>/<POCO>_UNIFICADO.las`), além de eventual `las_output/ARQUIVO_UNIFICADO.las` no modo de seleção manual global.
- **`csv_output/`**: Armazena os arquivos exportados pela Opção `[3]` no formato `csv_output/<POCO>_UNIFICADO.csv`.
- **`__pycache__/`**: Cache de bytecode gerado pelo interpretador Python.

---

## 3. Ambiente, Dependências e Portabilidade

### 3.1. Runtime e Bibliotecas ([requirements.txt](file:///c:/Users/Gabs/OneDrive/Facul/Facul/Python/Antigravity/requirements.txt))
O ambiente observado executa **Python 3.14.7 (Windows 64-bit)** com as seguintes dependências:

| Pacote | Versão Mínima | Responsabilidade |
| :--- | :--- | :--- |
| `dlisio` | `>=1.0.4` | Leitura binária de arquivos DLIS (`PhysicalFile`, `LogicalFile`, `Frame`, `Channel`, `Origin`) |
| `lasio` | `>=0.32` | Construção, leitura (`lasio.read`) e validação de arquivos LAS 2.0 |
| `numpy` | `>=2.0.0` | Arrays estruturados, máscaras vetorizadas, `float64`, `np.interp` e busca de nulos |
| `pint` | `>=0.24.0` | Conversão física oficial de unidades (`ureg.foot` $\rightarrow$ `ureg.meter`) |
| `questionary` | `>=2.1.0` | Prompts interativos no terminal (`select`, `checkbox`, `confirm`) |

### 3.2. Estratégia de Portabilidade Universal Multi-Máquina
O projeto foi estruturado para funcionar de forma autônoma em qualquer computador, sistema operacional (Windows, Linux, macOS) ou ambiente Python — seja após um clone via Git, cópia direta, unidade removível ou pastas sincronizadas em nuvem (OneDrive, Google Drive, etc.) onde o código-fonte é transferido sem o ambiente `site-packages` local:
- **Resolução Dinâmica de Caminhos (`pathlib.Path`)**: `main()` determina a raiz via `Path(__file__).resolve().parent`, tornando a descoberta de `.dlis`, `.las` e a criação de `./las_output/` e `./csv_output/` independentes do diretório de trabalho atual (`cwd`) ou de caminhos absolutos fixos. `sanitize_filename()` também remove caracteres inválidos tanto em Windows quanto em sistemas POSIX.
- **Auto-Provisionamento de Dependências (`garantir_dependencias()`)**: Executada antes de qualquer `import` de terceiros ([converter_dlis_para_las.py](file:///c:/Users/Gabs/OneDrive/Facul/Facul/Python/Antigravity/converter_dlis_para_las.py#L50-L83)), verifica cada módulo via `importlib.util.find_spec` e, caso ausente no interpretador ou `venv` ativo, instala automaticamente via `subprocess.check_call([sys.executable, "-m", "pip", "install", *faltantes])`. Em ambientes offline ou restritos, orienta executar `python -m pip install -r requirements.txt` antes de encerrar.
- **Codificação Portável de I/O**: Escrita explícita em `ascii` (com `errors="replace"`) para arquivos LAS 2.0 e `utf-8` (com `newline=""`) para arquivos CSV, evitando divergências de *codepage* (`cp1252` vs `UTF-8`) e quebras de linha entre sistemas operacionais.
- **Prevenção de Fechamento Abrupto (`__main__`)**: O bloco [converter_dlis_para_las.py](file:///c:/Users/Gabs/OneDrive/Facul/Facul/Python/Antigravity/converter_dlis_para_las.py#L1292-L1301) envolve `main()` em `try...except...finally` e executa `input("\nPressione ENTER para encerrar...")` (tratando `EOFError` para execuções em *pipes*/automação), permitindo leitura dos logs e erros mesmo quando iniciado por duplo clique no explorador de arquivos.

---

## 4. Fluxo Geral do Sistema

```mermaid
flowchart TD
    Start["Execução: python converter_dlis_para_las.py"] --> Deps["garantir_dependencias() via importlib + pip"]
    Deps --> Menu["exibir_menu_principal()"]

    Menu -- "[1]" --> SelDLIS["selecionar_arquivos_dlis() (questionary.checkbox)"]
    SelDLIS --> Exec1["executar_conversao() -> processar_arquivo_dlis() -> converter_frame_para_las()"]
    Exec1 --> OutLAS["./las_output/<POCO>/<POCO>_LF<idx>_<frame>.las"]

    Menu -- "[2]" --> Escopo2["fluxo_unificar_arquivos_las(): Escopo + Regra Colunas + Gaps + Formato"]
    Escopo2 --> Merge["unificar_conjunto_arquivos_las() -> mesclar_curvas_wellcad()"]
    Merge --> OutUnif["./las_output/<POCO>/<POCO>_UNIFICADO.las (ou ARQUIVO_UNIFICADO.las)"]

    Menu -- "[3]" --> Escopo3["fluxo_transformar_las_para_csv(): Subpasta ou Todas"]
    Escopo3 --> CheckUnif{"<POCO>_UNIFICADO.las existe?"}
    CheckUnif -- "Não (usuário confirma)" --> Merge
    CheckUnif -- "Sim" --> ToCSV["converter_las_para_csv()"]
    ToCSV --> OutCSV["./csv_output/<POCO>_UNIFICADO.csv"]

    Menu -- "[0] / q / sair" --> Exit["Encerramento"]
```

---

## 5. Detalhamento dos Módulos e Funções em [converter_dlis_para_las.py](file:///c:/Users/Gabs/OneDrive/Facul/Facul/Python/Antigravity/converter_dlis_para_las.py)

O código está organizado em 5 blocos lógicos dentro de um único arquivo:

### 5.1. Bootstrap, Constantes e Logging (`L50–L114`)
- `garantir_dependencias()`: Verifica e instala `numpy`, `lasio`, `dlisio`, `pint`, `questionary`.
- Constantes globais:
  - `EXACT_FT_TO_M = 0.3048`: Fator exato internacional usado como fallback caso `pint` não esteja disponível.
  - `SELECT_ALL_TOKEN = "__ALL__"`: Token interno para a primeira opção de listas `questionary.checkbox`.
  - `PINT_AVAILABLE`, `ureg`: Registro de unidades do `pint`.
  - `logger`: Logger `"dlis2las"` configurado no nível `INFO`.

### 5.2. Pipeline 1 — Conversão `DLIS` $\rightarrow$ `LAS 2.0` (`L121–L427`)
- `sanitize_filename(name: str) -> str`: Normaliza nomes de frames DLIS removendo colchetes, barras e caracteres inválidos no sistema de arquivos.
- `extrair_prefixo_poco(filename: str) -> str`: Extrai o prefixo alfanumérico inicial do arquivo `.dlis` em maiúsculas (ex.: `<POCO>__0001__SP.dlis` $\rightarrow$ `<POCO>`).
- `extrair_metadados_poco(lf, las: lasio.LASFile)`: Popula `WELL`, `COMP`, `FLD`, `SRVC`, `DATE` e `UWI` na seção `~Well` a partir de `lf.origins[0]`.
- `converter_profundidade_para_metros(depth_array, orig_unit, frame_name) -> tuple[np.ndarray, str, bool]`:
  - Detecta profundidade em pés quando `orig_unit` está em `('ft', 'f', 'feet', 'foot')` ou quando `orig_unit` está vazio/nulo e `frame_name` contém `'/.50/f'`.
  - Converte o vetor em `np.float64` via `ureg.foot` $\rightarrow$ `ureg.meter` (ou `EXACT_FT_TO_M` em fallback). Ex.: passo de `0.50 ft` torna-se exatamente `0.1524 m`.
- `converter_frame_para_las(lf, frame, lf_idx, prefixo_poco, output_dir) -> Path | None`:
  - Lê `frame.curves()`, remove `FRAMENO` e descarta frames *dummy/placeholder* (`len(non_dummy) <= 1 and len(curves_data) <= 10`).
  - Define o índice como `TIME` se `frame.index_type` indicar tempo, caso contrário `DEPT` (aplicando conversão para metros).
  - Filtra e registra `[AVISO]` para curvas multidimensionais (`ndim > 1`) ou não numéricas (`not np.issubdtype(..., np.number)`), mantendo compatibilidade estrita com LAS 2.0.
  - Desambigua mnemônicos repetidos com sufixo `_1`, `_2`, etc.
  - Grava `<POCO>_LF<lf_idx:02d>_<frame_sanitizado>.las` com `las.write(..., version=2.0)`.
- `processar_arquivo_dlis(filepath, base_output_dir) -> tuple[str, list[Path]]`: Cria `./las_output/<POCO>/` e itera por todos os `LogicalFile` e `Frame`.
- `selecionar_arquivos_dlis(arquivos_disponiveis) -> list[Path]`: Exibe checkboxes com `"Converter todos os arquivos"` no topo.
- `executar_conversao(arquivos_selecionados, output_dir)`: Orquestra o lote, imprime o resumo por poço e realiza **validação reversa** de todos os `.las` gerados com `lasio.read()`.

### 5.3. Pipeline 2 — Unificação `LAS` Estilo WellCAD (`L434–L959`)
- `normalizar_nome_coluna(mnemonic, permitir_sufixo_numerico) -> str`:
  - Modo estrito (`False`): retorna `mnemonic.strip().upper()`.
  - Modo sufixo numérico (`True`): remove sufixos `(_\d+|#\d+)$` (ex.: `CALI_1` e `CALI_2` convergem para a chave `CALI`).
- `mesclar_curvas_wellcad(segmentos, grid_dept, preencher_gaps, nome_curva) -> np.ndarray`:
  - Ordena os segmentos de uma mesma curva por `min_dept`.
  - Reamostra cada segmento para a malha regular `grid_dept` dentro de `[min_dept - 1e-4, max_dept + 1e-4]` via `np.interp`.
  - **Resolução de Sobreposições (*WellCAD Overlap Splice*)**: Quando dois segmentos possuem valores válidos simultaneamente em $[d_{\min}, d_{\max}]$, aplica interpolação linear ponderada:
    $$w(d) = \frac{d - d_{\min}}{d_{\max} - d_{\min}}, \quad V_{\text{final}}(d) = (1 - w(d)) \cdot V_{\text{atual}}(d) + w(d) \cdot V_{\text{próximo}}(d)$$
    Se a sobreposição ocorrer em ponto único ($|d_{\max} - d_{\min}| \le 10^{-5}$), aplica média aritmética ($w = 0.5$).
  - **Tratamento de *Gaps***: Se `preencher_gaps=True`, preenche `NaN`s internos entre o primeiro e o último índice válido da curva usando `np.interp` (estilo *Log Editor* do WellCAD). Caso `False`, mantém `NaN` (convertido em `NULL` na escrita).
- `escrever_las_formato_exemplo(...)`: Gera LAS 2.0 com `WRAP = YES`, `NULL = -999`, `STRT = 0.000000` (quando iniciado em zero), separadores `#------------------------------------------------------------` e dados na seção `~A` com a profundidade em linha isolada seguida dos valores das curvas em blocos de 5 colunas por linha (`>12.3f`).
- `escrever_las_formato_lasio(...)`: Gera LAS 2.0 padrão (`WRAP = NO`, `NULL = -9999.25`) utilizando `lasio.LASFile.write()`.
- `unificar_conjunto_arquivos_las(arquivos_las, out_filepath, permitir_sufixo_numerico, preencher_gaps, formato_exemplo) -> bool`:
  - Lê cada `.las`, coleta metadados de `~Well`, extrai pontos não-nulos (excluindo `NaN`, `-999.25`, `-9999.25`, `-999.0`), ordena e remove duplicatas de profundidade por segmento.
  - Calcula o passo mediano (`step_final`), ajustando valores próximos de `0.1524` ou `0.20` para exatidão.
  - Constrói `grid_dept` de `0.0` (se `formato_exemplo=True`) ou `round(min_dept_global, 4)` até `max_dept_global`.
  - Executa `mesclar_curvas_wellcad()` para cada curva e grava o arquivo final. Só retorna `False` em falhas fatais de I/O, ausência total de curvas válidas ou erro irrecuperável.
- `fluxo_unificar_arquivos_las(base_dir)`: Wizard interativo com 4 decisões:
  1. Escopo: subpasta específica (`<POCO>_UNIFICADO.las`), seleção manual global (`ARQUIVO_UNIFICADO.las`) ou todas as subpastas.
  2. Regra de colunas: estrita vs sufixo numérico.
  3. Tratamento de *gaps*: preencher linearmente vs manter `NULL`.
  4. Formato visual: Exemplo (`WRAP = YES`) vs Padrão `lasio` (`WRAP = NO`).

### 5.4. Pipeline 3 — Transformação `LAS` $\rightarrow$ `CSV` (`L966–L1230`)
- `converter_las_para_csv(las_path, output_csv_path) -> bool`:
  - Lê o arquivo `.las` usando `lasio.read(str(las_path), engine='normal')`.
  - Filtra e remove colunas auxiliares (`DEPT`, `DEPTH`, `TIME`, `FRAMENO`, `DUMM*`), mantendo `Depth` (`m`) como 1ª coluna seguida apenas dos logs geofísicos.
  - Formata a saída tabular com largura fixa alinhada à direita:
    - **Linha 1**: Nomes das colunas alinhados à direita (largura mínima `10`, ou maior se o nome/unidade exceder 10 caracteres), separados por vírgula.
    - **Linha 2**: Unidades alinhadas à direita (`         m` para `Depth`, espaços em branco para curvas sem unidade).
    - **Linhas 3+**: Profundidade formatada com `.4f` (quando passo tem mais de 2 casas decimais e `d < 10000.0`, ex.: `0.1524`) ou `.2f`; valores nulos (`NaN`, `NULL` do cabeçalho, `-999.0`, `-999.25`, `-9999.25`) normalizados para `-999.25` (`.2f`); valores válidos formatados com `:.6g`.
- `fluxo_transformar_las_para_csv(base_dir)`:
  - Permite selecionar uma subpasta específica ou todas as subpastas em `./las_output/`.
  - Caso algum poço selecionado não possua `<POCO>_UNIFICADO.las`, oferece unificação automática imediata via `questionary.confirm` chamando `unificar_conjunto_arquivos_las(..., permitir_sufixo_numerico=True, preencher_gaps=True, formato_exemplo=True)`.
  - Exporta para `./csv_output/<POCO>_UNIFICADO.csv`.

### 5.5. Menu Principal e Entrada (`L1237–L1301`)
- `exibir_menu_principal() -> str`: Aceita `"1"`, `"2"`, `"3"` ou comandos de saída (`"0"`, `"q"`, `"sair"`).
- `main()`: Despacha para o pipeline selecionado.

---

## 6. Convenções, Regras de Dados e Armadilhas Conhecidas

Para agentes que forem estender ou refatorar este código:

1. **Regra de Sincronização de Documentação**: O projeto adota a convenção de manter [IMPLEMENTATION_PLAN.md](file:///c:/Users/Gabs/OneDrive/Facul/Facul/Python/Antigravity/IMPLEMENTATION_PLAN.md) na raiz do projeto sincronizado 1:1 com qualquer novo planejamento de alteração.
2. **Arquitetura Monolítica Atual**: Toda a lógica de UI, I/O, parsing DLIS, interpolação WellCAD e exportação CSV está concentrada em [converter_dlis_para_las.py](file:///c:/Users/Gabs/OneDrive/Facul/Facul/Python/Antigravity/converter_dlis_para_las.py) (1301 linhas). Se forem adicionadas novas funcionalidades (ex.: testes automatizados, CLI via flags `argparse`, novos formatos ou cálculo de propriedades petrofísicas), recomenda-se modularizar em um pacote Python mantendo `converter_dlis_para_las.py` como ponto de entrada.
3. **Ausência de Suíte de Testes Automatizados**: Não há arquivos `test_*.py` ou configuração de `pytest` no repositório; a validação até o momento ocorreu por inspeção e scripts pontuais via CLI. Ao modificar `mesclar_curvas_wellcad` ou parsers, vale criar testes unitários isolados.
4. **Valores Nulos (*Null Sentinels*)**: Diferentes estágios utilizam `-999.25`, `-9999.25` ou `-999.0` (e `NaN` internamente). Ao ler ou comparar curvas, o código filtra explicitamente o conjunto `{NaN, -999.25, -9999.25, -999.0}`. Qualquer novo importador deve respeitar esses sentinelas.
5. **Defaults Fixos na Auto-Unificação da Opção `[3]`**: Quando a Opção `[3]` unifica poços pendentes automaticamente (subpastas em `las_output/<POCO>/` que ainda não possuem `<POCO>_UNIFICADO.las`), ela fixa `permitir_sufixo_numerico=True`, `preencher_gaps=True` e `formato_exemplo=True`. Caso precise de outra parametrização para um poço específico, execute a Opção `[2]` antes da Opção `[3]`.
6. **Formatação de Profundidade em `escrever_las_formato_exemplo()`**: Profundidades `< 1.0` são escritas com `>8.6f` e `>= 1.0` com `>7.5f`, e `STOP.M` com `>10.2f`. Para passos não-múltiplos exatos de 5 casas ou profundidades $\ge 10000\text{ m}$, o número continua válido no `lasio` (`engine='normal'`), porém ultrapassa a largura de 7 caracteres da coluna.
7. **Arquivos `.las` Unificados vs Frames Individuais**: Arquivos com sufixo `_UNIFICADO.las` vivem dentro da mesma subpasta `./las_output/<POCO>/` que os arquivos de frame individuais. Todas as rotinas de varredura das Opções `[2]` e `[3]` filtram `not a.name.endswith("_UNIFICADO.las")` ao coletar entradas de unificação — qualquer novo padrão de nomenclatura deve manter essa exclusão para evitar recursão de merge.
8. **Ciclo de Vida Dinâmico das Pastas de Saída**: Os diretórios `las_output/` e `csv_output/` são criados sob demanda pelas Opções `[1]`, `[2]` e `[3]` (`mkdir(parents=True, exist_ok=True)`), podendo ser recriados do zero a partir de quaisquer arquivos `*.dlis` colocados na raiz do projeto.
