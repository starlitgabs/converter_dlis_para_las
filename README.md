# Conversor e Unificador Petrofísico (`DLIS` $\rightarrow$ `LAS 2.0` $\rightarrow$ `CSV`)

Ferramenta interativa em linha de comando (CLI) escrita em Python para processar perfis geofísicos de poços (*well logs*), cobrindo desde a extração de arquivos binários `.dlis` até a unificação de múltiplas corridas em `.las` (com interpolação estilo WellCAD) e exportação tabular em `.csv`.

---

## Funcionalidades

Ao executar o script principal, um menu interativo oferece três pipelines integrados:

### `[1] Converter de DLIS para LAS`
- **Seleção interativa**: caixas de seleção (*checkboxes*) no terminal para escolher arquivos `.dlis` individuais ou marcar **"Converter todos os arquivos"**.
- **Organização por poço**: cria automaticamente subpastas dedicadas em `./las_output/<POCO>/` (ex.: `./las_output/2AA/`) e nomeia os arquivos como `<POCO>_LF<idx>_<frame>.las`.
- **Conversão automática de profundidade (`ft` $\rightarrow$ `m`)**: detecta índices em pés e converte para metros em `float64` usando `pint` (com *fallback* exato $1\text{ ft} = 0.3048\text{ m}$), atualizando `STRT`, `STOP`, `STEP` e `DEPT` no cabeçalho LAS.
- **Conformidade LAS 2.0**: extrai metadados do cabeçalho (`WELL`, `COMP`, `FLD`, `SRVC`, `DATE`, `UWI`), descarta frames *dummy/placeholder*, filtra curvas multidimensionais ou não numéricas com aviso em log e executa validação reversa via `lasio.read()`.

### `[2] Unificar arquivos LAS`
- **Escopo flexível**: permite unificar uma subpasta de poço específica (`<POCO>_UNIFICADO.las`), selecionar arquivos manualmente entre pastas (`ARQUIVO_UNIFICADO.las`) ou processar todas as subpastas de uma só vez.
- **Regra de agrupamento de colunas**: escolha entre considerar apenas mnemônicos **estritamente iguais** ou agrupar **sufixos numéricos** (ex.: `CALI`, `CALI_1`, `CALI_2` unificados na coluna `CALI`).
- **Interpolação estilo WellCAD**:
  - Reamostragem contínua sobre uma grade regular comum (`np.interp`).
  - Resolução automática de zonas de sobreposição (*overlap*) via *blending* linear ponderado (ou média aritmética em ponto único).
  - Opção interativa para preencher *gaps* internos por interpolação linear contínua (estilo *Log Editor*) ou mantê-los como `NULL`.
- **Formatos de saída**: escolha entre o formato customizado com `WRAP = YES` (`NULL = -999`, `STRT = 0.000000`) ou o formato padrão `lasio` (`WRAP = NO`, `NULL = -9999.25`).

### `[3] Transformar LAS para CSV`
- **Exportação tabular**: gera arquivos `./csv_output/<POCO>_UNIFICADO.csv` de largura fixa alinhada à direita, com `Depth` (`m`) na primeira coluna seguida apenas pelos logs geofísicos (linha 1: mnemônicos; linha 2: unidades; nulos padronizados em `-999.25`).
- **Auto-unificação sob demanda**: caso o arquivo `<POCO>_UNIFICADO.las` ainda não exista na subpasta selecionada, o script oferece gerá-lo automaticamente antes de exportar o `.csv`.

---

## Pré-requisitos e Instalação

- **Python 3.10+** (testado em Python 3.14.7)
- Dependências listadas em [`requirements.txt`](requirements.txt):
  - `dlisio>=1.0.4`
  - `lasio>=0.32`
  - `numpy>=2.0.0`
  - `pint>=0.24.0`
  - `questionary>=2.1.0`

### Instalação

Clone o repositório e instale as dependências:

```bash
git clone https://github.com/starlitgabs/converter_dlis_para_las.git
cd converter_dlis_para_las
python -m pip install -r requirements.txt
```

> **Nota de portabilidade:** ao executar `converter_dlis_para_las.py` em uma nova máquina ou ambiente virtual, a função `garantir_dependencias()` verifica automaticamente os pacotes necessários e instala eventuais módulos ausentes via `pip`.

---

## Como Usar

1. Coloque os arquivos `*.dlis` na raiz do diretório do projeto.
2. Execute o script:
   ```bash
   python converter_dlis_para_las.py
   ```
3. Escolha uma opção no menu principal digitando `1`, `2` ou `3` (ou `0` / `q` / `sair` para encerrar) e pressionando `Enter`.
4. Nos menus interativos, utilize as setas `↑`/`↓` para navegar, `Espaço` para marcar/desmarcar caixas de seleção e `Enter` para confirmar.

---

## Estrutura do Projeto

```text
converter_dlis_para_las/
├── converter_dlis_para_las.py   # Script principal com CLI e 3 pipelines
├── requirements.txt             # Dependências Python
├── IMPLEMENTATION_PLAN.md       # Plano técnico vivo (sincronizado 1:1)
├── architecture.md              # Documentação detalhada da arquitetura
├── README.md                    # Este arquivo
├── LICENSE                      # Licença GNU GPL v3.0
├── las_output/                  # Gerado em tempo de execução (ignorado pelo Git)
└── csv_output/                  # Gerado em tempo de execução (ignorado pelo Git)
```

Para detalhes internos de funções, convenções de nulos e fluxo de dados, consulte [`architecture.md`](architecture.md) e [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md).

---

## Licença

Este projeto está licenciado sob a **GNU General Public License v3.0 (GPL-3.0)** — consulte o arquivo [`LICENSE`](LICENSE) para o texto completo.
