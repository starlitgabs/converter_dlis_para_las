"""
Script Interativo de Conversão e Unificação de Arquivos DLIS para LAS 2.0
==========================================================================
Converte arquivos .dlis na pasta do projeto em arquivos .las (LAS versão 2.0),
organizando a saída em subpastas por poço (ex.: ./las_output/2AA/, ./las_output/2AR/).

Funcionalidades:
  - Menu interativo inicial com as opções:
      [1] Converter de DLIS para LAS
      [2] Unificar arquivos LAS
      [3] Transformar LAS para CSV
  - Opção 1:
      - Seleção de arquivos via caixas de seleção (checkboxes interativos com questionary),
        tendo como primeira opção "Converter todos os arquivos".
      - Cria subpastas dedicadas por poço a partir do prefixo do arquivo (ex.: 2AA, 2AR, 2LA, 2LI).
      - Converte canais de profundidade em pés ('ft') para metros ('m') com máxima exatidão
        utilizando a biblioteca 'pint' (com fallback para a constante exata 1 ft = 0.3048 m em float64).
      - Itera sobre todos os Logical Files (LF) e Frames de cada arquivo .dlis.
      - Ignora frames vazios ou de preenchimento (ex.: apenas canal DUMM com 4 linhas).
      - Preserva metadados do poço (~Well: WELL, COMP, FLD, SRVC, DATE, UWI/API).
      - Trata curvas 1D, filtra curvas multidimensionais (>1D) e strings não numéricas.
      - Sanitiza nomes de arquivos de saída e mnemônicos duplicados.
      - Valida reversamente cada arquivo .las gerado com lasio.read().
  - Opção 2:
      - Escolha entre unificar uma subpasta específica, selecionar arquivos manuais ou unificar todas as subpastas.
      - Escolha entre regra estrita de mesmo nome ou regra com agrupamento de sufixos numéricos (ex: CALI_1 -> CALI).
      - Fusão e interpolação no estilo do software WellCAD:
          * Reamostragem contínua para a grade comum.
          * Resolução automática de sobreposição (overlap) via interpolação linear ponderada (WellCAD Splice).
          * Escolha entre preencher gaps por interpolação (como o Log Editor do WellCAD) ou manter NULLs.
      - Escolha entre o formato customizado do exemplo (WRAP = YES, NULL = -999.000, STRT = 0.000000)
        ou o formato padrão do lasio (WRAP = NO).
  - Opção 3:
      - Transforma arquivos .las unificados em arquivos .csv no formato tabular idêntico ao exemplo_csv.csv.
      - Salva os arquivos gerados em ./csv_output/<POCO>_UNIFICADO.csv.
      - Mantém a coluna de profundidade ('Depth') como a primeira e apenas as colunas dos perfis geofísicos (logs).
      - Permite selecionar uma subpasta específica ou processar todas as subpastas, unificando na hora poços pendentes.
"""

import os
import sys
import re
import glob
import logging
import subprocess
import importlib.util
from pathlib import Path


def garantir_dependencias():
    """
    Verifica se todas as dependências obrigatórias estão instaladas na máquina atual.
    Caso o projeto seja aberto via OneDrive em outro computador onde falte algum pacote,
    realiza a instalação automática via pip ou pausa a janela para exibir o erro.
    """
    pacotes_obrigatorios = {
        "numpy": "numpy>=2.0.0",
        "lasio": "lasio>=0.32",
        "dlisio": "dlisio>=1.0.4",
        "pint": "pint>=0.24.0",
        "questionary": "questionary>=2.1.0",
    }

    faltantes = [
        espec for modulo, espec in pacotes_obrigatorios.items()
        if importlib.util.find_spec(modulo) is None
    ]

    if faltantes:
        print("=" * 70)
        print(f"Instalando pacotes ausentes neste computador: {', '.join(faltantes)}...")
        print("=" * 70)
        try:
            subprocess.check_call([sys.executable, "-m", "pip", "install", *faltantes])
            print("\nPacotes instalados com sucesso!\n")
        except Exception as e:
            print(f"\n[ERRO] Falha ao instalar automaticamente as dependências: {e}")
            print("Execute manualmente no terminal: python -m pip install -r requirements.txt")
            try:
                input("\nPressione ENTER para sair...")
            except EOFError:
                pass
            sys.exit(1)


garantir_dependencias()

import numpy as np
import lasio
import dlisio.dlis
import questionary

# Configuração da biblioteca de unidades para máxima exatidão
try:
    import pint
    ureg = pint.UnitRegistry()
    PINT_AVAILABLE = True
except ImportError:
    ureg = None
    PINT_AVAILABLE = False

# Fator internacional exato definido por acordo internacional (1 ft = 0.3048 m)
EXACT_FT_TO_M = 0.3048

# Identificador especial para a opção de selecionar todos os arquivos
SELECT_ALL_TOKEN = "__ALL__"

# Configuração de Logs
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S"
)
logger = logging.getLogger("dlis2las")


# ==============================================================================
# FUNÇÕES UTILITÁRIAS E CONVERSÃO DLIS -> LAS (OPÇÃO 1)
# ==============================================================================

def sanitize_filename(name: str) -> str:
    """Substitui caracteres inválidos para nomes de arquivos no Windows/Linux."""
    sanitized = re.sub(r'[\\/*?:"<>|]', '_', name)
    sanitized = re.sub(r'[\s,\[\]]+', '_', sanitized)
    sanitized = re.sub(r'_+', '_', sanitized).strip('._')
    return sanitized if sanitized else "frame"


def extrair_prefixo_poco(filename: str) -> str:
    """
    Extrai o prefixo do poço a partir do nome do arquivo.
    Exemplo: '2AA__0001__SP_2AA__0001__SP.dlis' -> '2AA'
    """
    stem = Path(filename).stem
    match = re.match(r'^([a-zA-Z0-9]+)', stem)
    if match:
        return match.group(1).upper()
    return stem


def extrair_metadados_poco(lf, las: lasio.LASFile):
    """Extrai cabeçalhos e metadados de origem do Logical File para o objeto LAS."""
    if not lf.origins:
        return

    orig = lf.origins[0]
    if getattr(orig, 'well_name', None):
        las.well['WELL'].value = str(orig.well_name).strip()
    if getattr(orig, 'company', None):
        las.well['COMP'].value = str(orig.company).strip()
    if getattr(orig, 'field_name', None):
        las.well['FLD'].value = str(orig.field_name).strip()
    if getattr(orig, 'producer_name', None):
        las.well['SRVC'].value = str(orig.producer_name).strip()
    if getattr(orig, 'creation_time', None):
        las.well['DATE'].value = str(orig.creation_time).strip()
    if getattr(orig, 'well_id', None):
        las.well['UWI'].value = str(orig.well_id).strip()


def converter_profundidade_para_metros(depth_array: np.ndarray, orig_unit: str, frame_name: str) -> tuple[np.ndarray, str, bool]:
    """
    Verifica se a unidade de profundidade é em pés e a converte para metros com precisão máxima.
    Retorna: (depth_array_convertido, nova_unidade, foi_convertido)
    """
    unit_lower = str(orig_unit).strip().lower() if orig_unit else ""
    frame_lower = str(frame_name).strip().lower()

    # Detectar se está em pés (ou pelo canal ou pela indicação /.50/f no frame)
    is_feet = unit_lower in ('ft', 'f', 'feet', 'foot') or ('/.50/f' in frame_lower and unit_lower in ('', 'none'))

    if not is_feet:
        return depth_array.astype(np.float64, copy=False), (orig_unit if orig_unit else "m"), False

    # Converte utilizando pint com precisão float64 ou fallback matemático exato
    depth_f64 = depth_array.astype(np.float64)
    if PINT_AVAILABLE and ureg:
        try:
            q_ft = depth_f64 * ureg.foot
            depth_m = q_ft.to(ureg.meter).magnitude
        except Exception as e:
            logger.warning(f"  Falha no pint ({e}), utilizando constante exata 0.3048.")
            depth_m = depth_f64 * EXACT_FT_TO_M
    else:
        depth_m = depth_f64 * EXACT_FT_TO_M

    return depth_m, "m", True


def converter_frame_para_las(lf, frame, lf_idx: int, prefixo_poco: str, output_dir: Path) -> Path | None:
    """Converte um Frame DLIS em um arquivo LAS 2.0 dentro da subpasta do poço."""
    try:
        curves_data = frame.curves()
    except Exception as e:
        logger.error(f"  Erro ao ler curvas do Frame {frame.name} (LF {lf_idx}): {e}")
        return None

    if curves_data is None or len(curves_data) == 0:
        logger.debug(f"  Frame {frame.name} está vazio.")
        return None

    field_names = [f for f in curves_data.dtype.names if f != 'FRAMENO']
    if not field_names:
        logger.debug(f"  Frame {frame.name} não possui canais de dados.")
        return None

    # Verificar se é apenas um frame de preenchimento (ex.: apenas DUMM com poucas amostras)
    non_dummy = [f for f in field_names if not f.upper().startswith('DUMM')]
    if len(non_dummy) <= 1 and len(curves_data) <= 10:
        logger.info(f"  LF {lf_idx:02d} | Frame {frame.name}: Ignorado (frame dummy/placeholder de {len(curves_data)} amostras).")
        return None

    las = lasio.LASFile()
    extrair_metadados_poco(lf, las)

    # Mapear canais para unidades e descrições
    channel_map = {ch.name: ch for ch in frame.channels}

    # Canal de Índice (Geralmente a primeira curva após FRAMENO)
    index_field = field_names[0]
    index_data = curves_data[index_field]
    index_channel = channel_map.get(index_field)

    raw_index_unit = ""
    if index_channel and index_channel.units:
        raw_index_unit = str(index_channel.units).strip()

    # Mnemônico padrão para o índice (DEPT se for profundidade)
    index_mnemonic = "DEPT"
    is_time_index = frame.index_type and "TIME" in str(frame.index_type).upper()
    if is_time_index:
        index_mnemonic = "TIME"

    # Converter profundidade de pés para metros se aplicável
    if not is_time_index:
        index_data_m, final_index_unit, foi_convertido = converter_profundidade_para_metros(
            index_data, raw_index_unit, frame.name
        )
        if foi_convertido:
            descr_index = f"Index Depth ({index_field}) [Convertido de {raw_index_unit or 'ft'} para m]"
            logger.info(
                f"  LF {lf_idx:02d} | Profundidade convertida de {raw_index_unit or 'ft'} para metros "
                f"(passo original ~ {index_data[1]-index_data[0]:.2f} ft -> {index_data_m[1]-index_data_m[0]:.4f} m)"
            )
        else:
            descr_index = f"Index Channel ({index_field})"
    else:
        index_data_m = index_data
        final_index_unit = raw_index_unit
        descr_index = f"Index Time ({index_field})"

    las.append_curve(
        index_mnemonic,
        index_data_m,
        unit=final_index_unit,
        descr=descr_index
    )

    # Configurar unidades na seção ~Well
    las.well.STRT.unit = final_index_unit
    las.well.STOP.unit = final_index_unit
    las.well.STEP.unit = final_index_unit

    # Adicionar demais curvas
    curvas_adicionadas = 0
    curvas_ignoradas = 0
    nomes_utilizados = {index_mnemonic}

    for f_name in field_names[1:]:
        data_col = curves_data[f_name]

        # Verificar dimensionalidade (LAS 2.0 suporta apenas 1D)
        if data_col.ndim > 1:
            logger.warning(f"  [AVISO] Curva '{f_name}' ignorada: multidimensional (shape={data_col.shape}).")
            curvas_ignoradas += 1
            continue

        # Verificar se os dados são numéricos
        if not np.issubdtype(data_col.dtype, np.number):
            logger.warning(f"  [AVISO] Curva '{f_name}' ignorada: tipo de dado não numérico ({data_col.dtype}).")
            curvas_ignoradas += 1
            continue

        # Tratar mnemônicos duplicados
        mnemonic = f_name
        sufixo = 1
        while mnemonic in nomes_utilizados:
            mnemonic = f"{f_name}_{sufixo}"
            sufixo += 1
        nomes_utilizados.add(mnemonic)

        ch = channel_map.get(f_name)
        unit = str(ch.units).strip() if (ch and ch.units) else ""
        descr = str(ch.long_name).strip() if (ch and hasattr(ch, 'long_name') and ch.long_name) else f_name

        las.append_curve(mnemonic, data_col, unit=unit, descr=descr)
        curvas_adicionadas += 1

    if curvas_adicionadas == 0:
        logger.warning(f"  LF {lf_idx:02d} | Frame {frame.name}: Nenhuma curva 1D numérica válida para exportar.")
        return None

    # Construir nome do arquivo de saída com o prefixo curto
    clean_frame_name = sanitize_filename(frame.name)
    out_filename = f"{prefixo_poco}_LF{lf_idx:02d}_{clean_frame_name}.las"
    out_path = output_dir / out_filename

    # Gravar arquivo LAS
    las.write(str(out_path), version=2.0)
    logger.info(f"  ✓ Gerado: {out_filename} ({len(curves_data)} linhas, {curvas_adicionadas + 1} curvas, profundidade em {final_index_unit})")
    return out_path


def processar_arquivo_dlis(filepath: Path, base_output_dir: Path) -> tuple[str, list[Path]]:
    """Processa um único arquivo .dlis, criando uma subpasta por poço para salvar seus .las."""
    prefixo_poco = extrair_prefixo_poco(filepath.name)
    poco_output_dir = base_output_dir / prefixo_poco
    poco_output_dir.mkdir(parents=True, exist_ok=True)

    logger.info(f"Processando: {filepath.name} -> Subpasta: ./las_output/{prefixo_poco}/")
    arquivos_gerados = []

    try:
        with dlisio.dlis.load(str(filepath)) as physical_file:
            for lf_idx, lf in enumerate(physical_file):
                for frame in lf.frames:
                    las_file = converter_frame_para_las(
                        lf=lf,
                        frame=frame,
                        lf_idx=lf_idx,
                        prefixo_poco=prefixo_poco,
                        output_dir=poco_output_dir
                    )
                    if las_file:
                        arquivos_gerados.append(las_file)
    except Exception as e:
        logger.error(f"Falha ao abrir ou processar '{filepath.name}': {e}", exc_info=True)

    return prefixo_poco, arquivos_gerados


def selecionar_arquivos_dlis(arquivos_disponiveis: list[Path]) -> list[Path]:
    """Exibe caixas de seleção interativas para os arquivos .dlis."""
    opcoes = [
        questionary.Choice(
            title="Converter todos os arquivos",
            value=SELECT_ALL_TOKEN
        )
    ]

    for arq in arquivos_disponiveis:
        tamanho_mb = arq.stat().st_size / (1024 * 1024)
        opcoes.append(
            questionary.Choice(
                title=f"{arq.name} ({tamanho_mb:.2f} MB)",
                value=arq
            )
        )

    while True:
        try:
            selecionados = questionary.checkbox(
                "Selecione os arquivos .dlis para converter (Use ↑/↓ para navegar, ESPAÇO para marcar e ENTER para confirmar):",
                choices=opcoes
            ).ask()
        except KeyboardInterrupt:
            print("\nOperação cancelada pelo usuário.")
            sys.exit(0)

        if selecionados is None:
            print("\nOperação cancelada pelo usuário.")
            sys.exit(0)

        if not selecionados:
            print("⚠️  Nenhum arquivo foi selecionado! Use a barra de ESPAÇO para marcar ao menos uma caixa antes de apertar ENTER.\n")
            continue

        if SELECT_ALL_TOKEN in selecionados:
            return arquivos_disponiveis

        return selecionados


def executar_conversao(arquivos_selecionados: list[Path], output_dir: Path):
    """Executa a conversão DLIS -> LAS."""
    output_dir.mkdir(exist_ok=True)

    print("\n" + "-" * 70)
    logger.info(f"Iniciando conversão de {len(arquivos_selecionados)} arquivo(s) .dlis selecionado(s)...")
    logger.info(f"Diretório raiz de saída: {output_dir}")
    logger.info(f"Biblioteca 'pint' ativa: {PINT_AVAILABLE}")
    print("-" * 70)

    resumo_por_poco = {}
    todos_las_gerados = []

    for dlis_file in arquivos_selecionados:
        prefixo, las_gerados = processar_arquivo_dlis(dlis_file, output_dir)
        resumo_por_poco[prefixo] = len(las_gerados)
        todos_las_gerados.extend(las_gerados)
        print("-" * 70)

    print("\n" + "=" * 70)
    print("RESUMO DA CONVERSÃO ORGANIZADA POR SUBPASTAS (TODOS EM METROS):")
    print(f"Total de arquivos .dlis processados: {len(arquivos_selecionados)}")
    print(f"Total de arquivos .las gerados:      {len(todos_las_gerados)}")
    print(f"Diretório de saída:                  {output_dir}")
    print("\nDetalhamento por Poço / Subpasta:")
    for prefixo, qtd in resumo_por_poco.items():
        subpasta = output_dir / prefixo
        print(f"  • Subpasta '{prefixo}/': {qtd} arquivos .las gerados  ({subpasta})")
    print("=" * 70 + "\n")

    if todos_las_gerados:
        logger.info("Iniciando validação reversa dos arquivos .las gerados...")
        erros_validacao = 0
        for las_path in todos_las_gerados:
            try:
                lasio.read(str(las_path))
            except Exception as e:
                logger.error(f"Erro ao validar {las_path.name}: {e}")
                erros_validacao += 1

        if erros_validacao == 0:
            logger.info(f"Todos os {len(todos_las_gerados)} arquivos .las foram validados com sucesso pela biblioteca lasio!")
        else:
            logger.warning(f"{erros_validacao} arquivos apresentaram erros na validação.")


# ==============================================================================
# FUNÇÕES DE UNIFICAÇÃO DE ARQUIVOS LAS (OPÇÃO 2) - LÓGICA WELLCAD
# ==============================================================================

def normalizar_nome_coluna(mnemonic: str, permitir_sufixo_numerico: bool) -> str:
    """
    Retorna a chave canônica da coluna dependendo da regra escolhida pelo usuário.
    Se permitir_sufixo_numerico=True, remove sufixos como '_1', '_2', '#1'.
    Ex.: 'CALI_1' -> 'CALI'
    """
    m = mnemonic.strip().upper()
    if permitir_sufixo_numerico:
        m_base = re.sub(r'(_\d+|#\d+)$', '', m)
        return m_base if m_base else m
    return m


def mesclar_curvas_wellcad(segmentos: list[dict], grid_dept: np.ndarray,
                           preencher_gaps: bool, nome_curva: str) -> np.ndarray:
    """
    Aplica a lógica de fusão e interpolação do WellCAD para uma mesma curva presente em múltiplos arquivos/segmentos:
      1. Reamostra cada segmento para a grade de profundidade contínua (np.interp).
      2. Nas zonas onde ambos os segmentos se sobrepõem, aplica interpolação linear ponderada (WellCAD Splice).
      3. Se preencher_gaps=True, preenche os vazios entre corridas por interpolação linear (WellCAD Log Editor).
      4. Onde não há dados, retorna np.nan.
    """
    num_pts = len(grid_dept)
    if not segmentos:
        return np.full(num_pts, np.nan, dtype=np.float64)

    # Ordena os segmentos pela profundidade inicial
    seg_ordenados = sorted(segmentos, key=lambda s: s['min_dept'])

    # Segmento base: reamostrar primeiro segmento na malha comum
    base_seg = seg_ordenados[0]
    out_vals = np.full(num_pts, np.nan, dtype=np.float64)

    # Preencher pontos do primeiro segmento dentro do seu domínio
    mask_0 = (grid_dept >= (base_seg['min_dept'] - 1e-4)) & (grid_dept <= (base_seg['max_dept'] + 1e-4))
    if np.any(mask_0):
        # Reamostra linearmente os pontos originais sobre os pontos correspondentes da grade
        out_vals[mask_0] = np.interp(grid_dept[mask_0], base_seg['depths'], base_seg['values'])

    # Acumular com os próximos segmentos sucessivamente
    for next_seg in seg_ordenados[1:]:
        next_vals = np.full(num_pts, np.nan, dtype=np.float64)
        mask_next = (grid_dept >= (next_seg['min_dept'] - 1e-4)) & (grid_dept <= (next_seg['max_dept'] + 1e-4))
        if np.any(mask_next):
            next_vals[mask_next] = np.interp(grid_dept[mask_next], next_seg['depths'], next_seg['values'])

        # Encontrar pontos onde ambos têm dados (zona de sobreposição/overlap)
        overlap_mask = ~np.isnan(out_vals) & ~np.isnan(next_vals)

        if np.any(overlap_mask):
            over_dept = grid_dept[overlap_mask]
            d_min = over_dept.min()
            d_max = over_dept.max()

            logger.info(
                f"  [WELLCAD INTERPOLATE] Curva '{nome_curva}': sobreposição em [{d_min:.2f} m .. {d_max:.2f} m] "
                f"suavizada por interpolação linear ponderada entre '{base_seg['arquivo']}' e '{next_seg['arquivo']}'."
            )

            if abs(d_max - d_min) > 1e-5:
                # Transição linear suave: w varia de 0 no início até 1 no fim do overlap
                w = (over_dept - d_min) / (d_max - d_min)
                out_vals[overlap_mask] = (1.0 - w) * out_vals[overlap_mask] + w * next_vals[overlap_mask]
            else:
                # Sobreposição em um único ponto: média aritmética (WellCAD Average)
                out_vals[overlap_mask] = 0.5 * (out_vals[overlap_mask] + next_vals[overlap_mask])

        # Preencher os pontos que pertencem exclusivamente ao próximo segmento
        only_next_mask = np.isnan(out_vals) & ~np.isnan(next_vals)
        out_vals[only_next_mask] = next_vals[only_next_mask]
        base_seg = next_seg

    # Tratamento de Gaps (Espaços Vazios entre o fim de uma corrida e início da outra)
    if preencher_gaps:
        valid_indices = np.where(~np.isnan(out_vals))[0]
        if len(valid_indices) > 1:
            primeiro_idx = valid_indices[0]
            ultimo_idx = valid_indices[-1]

            # Interpola linearmente apenas os gaps INTERNOS (entre o primeiro e o último ponto válido)
            internal_nan_mask = np.isnan(out_vals) & (np.arange(num_pts) >= primeiro_idx) & (np.arange(num_pts) <= ultimo_idx)
            if np.any(internal_nan_mask):
                logger.info(f"  [WELLCAD LOG EDITOR] Curva '{nome_curva}': preenchendo {np.sum(internal_nan_mask)} pontos de gap interno por interpolação linear contínua.")
                out_vals[internal_nan_mask] = np.interp(
                    grid_dept[internal_nan_mask],
                    grid_dept[valid_indices],
                    out_vals[valid_indices]
                )

    return out_vals


def escrever_las_formato_exemplo(out_path: Path, grid_dept: np.ndarray, step_val: float,
                                 curves_dict: dict[str, np.ndarray], curve_metadata: dict[str, dict],
                                 well_info: dict[str, str], null_val: float = -999.0):
    """
    Gera o arquivo LAS no formato idêntico ao modelo fornecido pelo usuário:
      - WRAP = YES
      - NULL = -999.000
      - STRT = 0.000000 m
      - Divisores com '#------------------------------------------------------------'
      - Seção ~A com profundidade na primeira linha e 5 valores por linha
    """
    strt_val = grid_dept[0]
    stop_val = grid_dept[-1]
    num_pts = len(grid_dept)

    linhas = []
    linhas.append("#------------------------------------------------------------")
    linhas.append("~VERSION INFORMATION")
    linhas.append(f"{'VERS.':<20}2.0  :CWLS LOG ASCII STANDARD - VERSION 2.0")
    linhas.append(f"{'WRAP.':<20}YES  :MULTIPLE LINES PER DEPTH STEP")
    linhas.append("#------------------------------------------------------------")
    linhas.append("~WELL INFORMATION")
    linhas.append(f"{'STRT.M':<15}{strt_val:>10.6f}  :FIRST INDEX VALUE")
    linhas.append(f"{'STOP.M':<15}{stop_val:>10.2f}  :LAST INDEX VALUE")
    linhas.append(f"{'STEP.M':<15}{step_val:>10.6f}  :STEP")
    linhas.append(f"{'NULL.':<15}{int(null_val):>10}  :NULL VALUE")
    linhas.append(f"{'COMP.':<25}:{well_info.get('COMP', '')}")
    linhas.append(f"{'WELL.':<25}:{well_info.get('WELL', '')}")
    linhas.append(f"{'FLD.':<25}:{well_info.get('FLD', '')}")
    linhas.append(f"{'LOC.':<25}:{well_info.get('LOC', '')}")
    linhas.append(f"{'SRVC.':<25}:{well_info.get('SRVC', '')}")
    linhas.append(f"{'CTRY.':<25}:{well_info.get('CTRY', '')}")
    linhas.append(f"{'STAT.':<25}:{well_info.get('STAT', '')}")
    linhas.append(f"{'CNTY.':<25}:{well_info.get('CNTY', '')}")
    linhas.append(f"{'DATE.':<25}:{well_info.get('DATE', '')}")
    linhas.append(f"{'API.':<25}:{well_info.get('API', '')}")
    linhas.append("#------------------------------------------------------------")
    linhas.append("~CURVE INFORMATION")
    linhas.append(f"{'DEPT.M':<25}:DEPTH")
    for mnem, meta in curve_metadata.items():
        unit_str = f".{meta['unit']}" if meta['unit'] else "."
        curve_header = f"{mnem}{unit_str}"
        descr = meta.get('descr', mnem)
        linhas.append(f"{curve_header:<25}:{descr}")
    linhas.append("#------------------------------------------------------------")
    linhas.append("~PARAMETER INFORMATION")
    linhas.append("#------------------------------------------------------------")
    linhas.append("~OTHER")
    linhas.append("#------------------------------------------------------------")
    linhas.append("~A")

    # Matriz de dados das curvas
    curve_names = list(curve_metadata.keys())
    data_matrix = np.column_stack([curves_dict[c] for c in curve_names])

    # Substitui NaNs pelo valor nulo
    data_matrix = np.nan_to_num(data_matrix, nan=null_val)

    with open(out_path, "w", encoding="ascii", errors="replace") as f:
        f.write("\n".join(linhas) + "\n")
        for idx in range(num_pts):
            d_str = f"  {grid_dept[idx]:>8.6f}\n" if grid_dept[idx] < 1.0 else f"   {grid_dept[idx]:>7.5f}\n"
            f.write(d_str)

            vals = data_matrix[idx]
            for start_i in range(0, len(vals), 5):
                chunk = vals[start_i:start_i + 5]
                chunk_str = "".join(f"{v:>12.3f}" for v in chunk) + "\n"
                f.write(chunk_str)


def escrever_las_formato_lasio(out_path: Path, grid_dept: np.ndarray, step_val: float,
                               curves_dict: dict[str, np.ndarray], curve_metadata: dict[str, dict],
                               well_info: dict[str, str], null_val: float = -9999.25):
    """Grava o arquivo LAS unificado no formato padrão do lasio (WRAP = NO)."""
    las = lasio.LASFile()
    las.well.STRT.value = float(grid_dept[0])
    las.well.STOP.value = float(grid_dept[-1])
    las.well.STEP.value = float(step_val)
    las.well.NULL.value = float(null_val)
    las.well.STRT.unit = "M"
    las.well.STOP.unit = "M"
    las.well.STEP.unit = "M"

    for k, v in well_info.items():
        if k in las.well:
            las.well[k].value = v

    las.append_curve("DEPT", grid_dept, unit="M", descr="DEPTH")
    for mnem, meta in curve_metadata.items():
        vals = np.nan_to_num(curves_dict[mnem], nan=null_val)
        las.append_curve(mnem, vals, unit=meta.get("unit", ""), descr=meta.get("descr", mnem))

    las.write(str(out_path), version=2.0)


def unificar_conjunto_arquivos_las(arquivos_las: list[Path], out_filepath: Path,
                                   permitir_sufixo_numerico: bool, preencher_gaps: bool,
                                   formato_exemplo: bool) -> bool:
    """
    Unifica um conjunto de arquivos .las em um único arquivo utilizando interpolação estilo WellCAD.
    Retorna True se gerado com sucesso, False apenas em última instância de erro fatal.
    """
    if not arquivos_las:
        logger.warning("Nenhum arquivo para unificar.")
        return False

    logger.info(f"Iniciando unificação de {len(arquivos_las)} arquivos para: {out_filepath.name}")
    logger.info(f"Regra de colunas: {'Nome base + Sufixo numérico' if permitir_sufixo_numerico else 'Nome estritamente igual'}")
    logger.info(f"Tratamento de Gaps: {'Preencher por interpolação linear (WellCAD Log Editor)' if preencher_gaps else 'Manter NULLs'}")
    logger.info(f"Formato visual: {'Formato do Exemplo (WRAP=YES, STRT=0m)' if formato_exemplo else 'Formato Padrão lasio (WRAP=NO)'}")

    passos_encontrados = []
    min_dept_global = float('inf')
    max_dept_global = float('-inf')

    grupos_colunas = {}
    well_info_unificado = {}
    display_names = {}

    for las_p in arquivos_las:
        try:
            las = lasio.read(str(las_p))
        except Exception as e:
            logger.error(f"[ERRO FATAL] Impossível ler o arquivo '{las_p.name}': {e}")
            return False

        for item in ('WELL', 'COMP', 'FLD', 'LOC', 'SRVC', 'CTRY', 'STAT', 'CNTY', 'DATE', 'API'):
            if item in las.well and las.well[item].value and item not in well_info_unificado:
                well_info_unificado[item] = str(las.well[item].value).strip()

        if not las.curves:
            continue

        dept_curve = las.curves[0]
        dept_vals = np.array(dept_curve.data, dtype=np.float64)
        if len(dept_vals) < 2:
            continue

        step_calc = abs(float(dept_vals[1] - dept_vals[0]))
        if step_calc > 0:
            passos_encontrados.append(step_calc)

        min_dept_global = min(min_dept_global, float(dept_vals.min()))
        max_dept_global = max(max_dept_global, float(dept_vals.max()))

        for c in las.curves[1:]:
            c_data = np.array(c.data, dtype=np.float64)
            valid_mask = ~np.isnan(c_data) & (c_data != -999.25) & (c_data != -9999.25) & (c_data != -999.0)

            if not np.any(valid_mask):
                continue

            valid_depths = dept_vals[valid_mask]
            valid_values = c_data[valid_mask]

            # Ordenar por profundidade para garantir interpolação estritamente monótona
            sort_order = np.argsort(valid_depths)
            valid_depths = valid_depths[sort_order]
            valid_values = valid_values[sort_order]

            # Remover profundidades duplicadas no mesmo segmento se houver
            unique_d, unique_indices = np.unique(valid_depths, return_index=True)
            valid_depths = unique_d
            valid_values = valid_values[unique_indices]

            min_d = float(valid_depths.min())
            max_d = float(valid_depths.max())

            chave = normalizar_nome_coluna(c.mnemonic, permitir_sufixo_numerico)

            if chave not in display_names:
                display_names[chave] = c.mnemonic.strip()

            seg_info = {
                'arquivo': las_p.name,
                'curva_orig': c.mnemonic,
                'unit': str(c.unit).strip() if c.unit else "",
                'descr': str(c.descr).strip() if c.descr else c.mnemonic,
                'min_dept': min_d,
                'max_dept': max_d,
                'depths': valid_depths,
                'values': valid_values
            }
            grupos_colunas.setdefault(chave, []).append(seg_info)

    if not grupos_colunas:
        logger.error("[ERRO FATAL] Nenhuma curva com dados válidos encontrada nos arquivos selecionados.")
        return False

    # Determinar passo e malha contínua
    passo_mediano = float(np.median(passos_encontrados)) if passos_encontrados else 0.20
    if abs(passo_mediano - 0.1524) < 0.001:
        step_final = 0.1524
    elif abs(passo_mediano - 0.20) < 0.001:
        step_final = 0.20
    else:
        step_final = round(passo_mediano, 4)

    start_dept = 0.0 if formato_exemplo else round(min_dept_global, 4)
    end_dept = max_dept_global

    num_pontos = int(round((end_dept - start_dept) / step_final)) + 1
    grid_dept = start_dept + np.arange(num_pontos, dtype=np.float64) * step_final

    logger.info(f"Grade de profundidade construída: {start_dept:.4f} m .. {end_dept:.4f} m (Passo: {step_final} m, Total: {num_pontos} pontos)")

    # Fusão WellCAD para cada grupo de colunas
    curves_unificadas = {}
    curve_metadata = {}

    for chave, segmentos in grupos_colunas.items():
        mnem_final = display_names[chave]
        unit_final = segmentos[0]['unit']
        descr_final = segmentos[0]['descr']
        curve_metadata[mnem_final] = {'unit': unit_final, 'descr': descr_final}

        try:
            col_vals = mesclar_curvas_wellcad(
                segmentos=segmentos,
                grid_dept=grid_dept,
                preencher_gaps=preencher_gaps,
                nome_curva=mnem_final
            )
            curves_unificadas[mnem_final] = col_vals
        except Exception as e:
            logger.error(f"[ERRO FATAL] Falha inesperada ao mesclar a curva '{mnem_final}': {e}", exc_info=True)
            return False

    # Gravar arquivo LAS
    null_val = -999.0 if formato_exemplo else -9999.25
    out_filepath.parent.mkdir(parents=True, exist_ok=True)

    try:
        if formato_exemplo:
            escrever_las_formato_exemplo(
                out_path=out_filepath,
                grid_dept=grid_dept,
                step_val=step_final,
                curves_dict=curves_unificadas,
                curve_metadata=curve_metadata,
                well_info=well_info_unificado,
                null_val=null_val
            )
        else:
            escrever_las_formato_lasio(
                out_path=out_filepath,
                grid_dept=grid_dept,
                step_val=step_final,
                curves_dict=curves_unificadas,
                curve_metadata=curve_metadata,
                well_info=well_info_unificado,
                null_val=null_val
            )
    except Exception as e:
        logger.error(f"[ERRO FATAL] Falha ao escrever arquivo LAS '{out_filepath}': {e}")
        return False

    logger.info(f"✓ Arquivo unificado gerado com sucesso: {out_filepath} ({num_pontos} pontos, {len(curves_unificadas)} curvas)")
    return True


def fluxo_unificar_arquivos_las(base_dir: Path):
    """Fluxo interativo completo da Opção 2."""
    las_output_dir = base_dir / "las_output"
    if not las_output_dir.exists():
        print(f"\n[AVISO] A pasta '{las_output_dir}' ainda não existe. Execute primeiro a opção [1] para converter arquivos.")
        return

    subpastas = sorted([p for p in las_output_dir.iterdir() if p.is_dir()])
    if not subpastas:
        print(f"\n[AVISO] Nenhuma subpasta encontrada em '{las_output_dir}'.")
        return

    print("\n" + "=" * 70)
    print("         UNIFICAR ARQUIVOS LAS (INTERPOLAÇÃO ESTILO WELLCAD)")
    print("=" * 70)

    # Etapa 1: Escopo de Seleção
    opcoes_escopo = [
        questionary.Choice(
            title="1) Unificar uma subpasta de um poço específico (ex: 2AA, 2AR, etc.)",
            value="subpasta"
        ),
        questionary.Choice(
            title="2) Selecionar arquivos .las manualmente em uma lista (Checkboxes)",
            value="manual"
        ),
        questionary.Choice(
            title="3) Unificar todas as subpastas (gera 1 arquivo unificado para cada poço)",
            value="todas"
        )
    ]

    escopo = questionary.select("Escolha o escopo da unificação:", choices=opcoes_escopo).ask()
    if not escopo:
        return

    # Etapa 2: Escolha da regra de nomes de colunas
    opcoes_regra = [
        questionary.Choice(
            title="Opção 1: Considerar apenas o mesmo nome estrito (ex: unifica 'DT' com 'DT'; mantém 'CALI' e 'CALI_1' separados)",
            value=False
        ),
        questionary.Choice(
            title="Opção 2: Considerar sufixo numérico (ex: unifica 'CALI', 'CALI_1' e 'CALI_2' na coluna 'CALI')",
            value=True
        )
    ]
    permitir_sufixos = questionary.select("Como deseja tratar as colunas de dados?", choices=opcoes_regra).ask()
    if permitir_sufixos is None:
        return

    # Etapa 3: Escolha do tratamento de Gaps (WellCAD Log Editor vs Apenas Overlap)
    opcoes_gaps = [
        questionary.Choice(
            title="Opção 1: Preencher gaps entre corridas por interpolação linear (estilo Log Editor do WellCAD)",
            value=True
        ),
        questionary.Choice(
            title="Opção 2: Interpolar apenas as zonas de overlap e manter os gaps vazios como NULL (-999)",
            value=False
        )
    ]
    preencher_gaps = questionary.select("Como deseja tratar os intervalos vazios (gaps) entre corridas?", choices=opcoes_gaps).ask()
    if preencher_gaps is None:
        return

    # Etapa 4: Escolha do formato de saída
    opcoes_formato = [
        questionary.Choice(
            title="Opção 1: Formato do Exemplo (WRAP=YES, NULL=-999.000, STRT=0.000000m, 5 valores por linha)",
            value=True
        ),
        questionary.Choice(
            title="Opção 2: Formato Padrão lasio (WRAP=NO, 1 linha por passo de profundidade)",
            value=False
        )
    ]
    formato_exemplo = questionary.select("Escolha o formato visual do arquivo .las gerado:", choices=opcoes_formato).ask()
    if formato_exemplo is None:
        return

    # Execução baseada no escopo
    if escopo == "subpasta":
        opcoes_sub = [questionary.Choice(title=f"Subpasta {p.name}/ ({len(list(p.glob('*.las')))} arquivos)", value=p) for p in subpastas]
        sub_escolhida = questionary.select("Escolha qual subpasta deseja unificar:", choices=opcoes_sub).ask()
        if not sub_escolhida:
            return

        arqs_sub = sorted([a for a in sub_escolhida.glob("*.las") if not a.name.endswith("_UNIFICADO.las")])
        escolha_sub_modo = questionary.select(
            f"Como deseja unificar a subpasta '{sub_escolhida.name}'?",
            choices=[
                questionary.Choice(title=f"Unificar todos os {len(arqs_sub)} arquivos .las desta subpasta", value="all"),
                questionary.Choice(title="Escolher arquivos específicos via checkboxes", value="pick")
            ]
        ).ask()

        if escolha_sub_modo == "all":
            arquivos_para_unificar = arqs_sub
        else:
            cb_choices = [questionary.Choice(title=a.name, value=a) for a in arqs_sub]
            arquivos_para_unificar = questionary.checkbox("Marque os arquivos .las que deseja unificar:", choices=cb_choices).ask()
            if not arquivos_para_unificar:
                print("Nenhum arquivo selecionado.")
                return

        out_name = f"{sub_escolhida.name}_UNIFICADO.las"
        out_file = sub_escolhida / out_name
        sucesso = unificar_conjunto_arquivos_las(
            arquivos_las=arquivos_para_unificar,
            out_filepath=out_file,
            permitir_sufixo_numerico=permitir_sufixos,
            preencher_gaps=preencher_gaps,
            formato_exemplo=formato_exemplo
        )
        if sucesso:
            print(f"\n🎉 Unificação concluída com sucesso! Arquivo salvo em: {out_file}\n")

    elif escopo == "manual":
        todos_las = sorted(las_output_dir.rglob("*.las"))
        todos_las = [a for a in todos_las if not a.name.endswith("_UNIFICADO.las")]

        opcoes_cb = [questionary.Choice(title="Unificar todos os arquivos", value=SELECT_ALL_TOKEN)]
        for a in todos_las:
            opcoes_cb.append(questionary.Choice(title=f"{a.parent.name}/{a.name}", value=a))

        sel = questionary.checkbox("Selecione os arquivos .las que deseja unificar:", choices=opcoes_cb).ask()
        if not sel:
            print("Nenhum arquivo selecionado.")
            return

        if SELECT_ALL_TOKEN in sel:
            arquivos_para_unificar = todos_las
        else:
            arquivos_para_unificar = sel

        out_file = las_output_dir / "ARQUIVO_UNIFICADO.las"
        sucesso = unificar_conjunto_arquivos_las(
            arquivos_las=arquivos_para_unificar,
            out_filepath=out_file,
            permitir_sufixo_numerico=permitir_sufixos,
            preencher_gaps=preencher_gaps,
            formato_exemplo=formato_exemplo
        )
        if sucesso:
            print(f"\n🎉 Unificação concluída com sucesso! Arquivo salvo em: {out_file}\n")

    elif escopo == "todas":
        print("\nProcessando todas as subpastas individualmente...\n")
        erros_total = 0
        sucessos_total = 0
        for sub in subpastas:
            arqs = sorted([a for a in sub.glob("*.las") if not a.name.endswith("_UNIFICADO.las")])
            if not arqs:
                continue
            out_file = sub / f"{sub.name}_UNIFICADO.las"
            sucesso = unificar_conjunto_arquivos_las(
                arquivos_las=arqs,
                out_filepath=out_file,
                permitir_sufixo_numerico=permitir_sufixos,
                preencher_gaps=preencher_gaps,
                formato_exemplo=formato_exemplo
            )
            if sucesso:
                sucessos_total += 1
            else:
                erros_total += 1
            print("-" * 70)

        print(f"\nResumo da Unificação por Subpastas:")
        print(f"  • Subpastas unificadas com sucesso: {sucessos_total}")
        print(f"  • Subpastas com erro fatal:         {erros_total}")


# ==============================================================================
# FUNÇÕES DE TRANSFORMAÇÃO LAS -> CSV (OPÇÃO 3) - MODELO EXEMPLO_CSV
# ==============================================================================

def converter_las_para_csv(las_path: Path, output_csv_path: Path) -> bool:
    """
    Transforma um arquivo .las em um arquivo CSV seguindo exatamente o formato do exemplo_csv.csv:
      - Linha 1: Cabeçalho com 'Depth' na 1ª coluna e os mnemônicos dos logs nas demais (largura fixa 10).
      - Linha 2: Unidade 'm' na 1ª coluna e as unidades das curvas nas demais (largura fixa 10).
      - Linhas 3+: Valores de profundidade e das curvas, com nulos padronizados para -999.25 (largura fixa 10).
    """
    try:
        las = lasio.read(str(las_path), engine='normal')
    except Exception as e:
        logger.error(f"[ERRO] Falha ao ler o arquivo LAS '{las_path.name}': {e}")
        return False

    if not las.curves:
        logger.error(f"[ERRO] O arquivo '{las_path.name}' não possui curvas de dados.")
        return False

    # Primeira curva é sempre o índice de profundidade
    depth_curve = las.curves[0]
    depth_vals = np.array(depth_curve.data, dtype=np.float64)
    total_linhas = len(depth_vals)

    # Identificar curvas de logs (exclui canais de índice e dummies redundantes)
    curvas_logs = []
    nomes_ignorados = {'DEPT', 'DEPTH', 'TIME', 'FRAMENO', 'DUMM'}
    for c in las.curves[1:]:
        m_upper = c.mnemonic.strip().upper()
        if m_upper in nomes_ignorados or m_upper.startswith('DUMM'):
            continue
        curvas_logs.append(c)

    if not curvas_logs:
        logger.warning(f"[AVISO] O arquivo '{las_path.name}' não possui curvas de logs além da profundidade.")
        return False

    # Definir largura fixa por coluna (mínimo 10 caracteres como em exemplo_csv.csv)
    col_widths = [10]  # para Depth
    col_headers = ["Depth"]
    col_units = ["m"]

    for c in curvas_logs:
        mnem = c.mnemonic.strip()
        unit = str(c.unit).strip() if c.unit else ""
        w = max(10, len(mnem), len(unit))
        col_widths.append(w)
        col_headers.append(mnem)
        col_units.append(unit)

    # Construir Linha 1 (Mnemônicos) e Linha 2 (Unidades)
    linha1 = ",".join(f"{h:>{col_widths[i]}}" for i, h in enumerate(col_headers))
    linha2 = ",".join(f"{u:>{col_widths[i]}}" if u else " " * col_widths[i] for i, u in enumerate(col_units))

    # Matriz de dados dos logs
    data_logs = [np.array(c.data, dtype=np.float64) for c in curvas_logs]

    # Identificar valor nulo definido no arquivo LAS
    null_val = None
    if 'NULL' in las.well and las.well['NULL'].value is not None:
        try:
            null_val = float(las.well['NULL'].value)
        except (ValueError, TypeError):
            null_val = None

    # Determinar formatação da profundidade com base no passo
    step_val = 0.20
    if len(depth_vals) > 1:
        step_val = abs(float(depth_vals[1] - depth_vals[0]))
    is_step_multidecimal = abs(step_val - round(step_val, 2)) > 1e-4

    output_csv_path.parent.mkdir(parents=True, exist_ok=True)
    logger.info(f"Gerando CSV: '{output_csv_path.name}' ({total_linhas} linhas, {len(curvas_logs) + 1} colunas)...")

    # Escrita eficiente do arquivo CSV
    with open(output_csv_path, "w", encoding="utf-8", errors="replace", newline="") as f:
        f.write(linha1 + "\n")
        f.write(linha2 + "\n")

        for row_idx in range(total_linhas):
            d = depth_vals[row_idx]
            w_dept = col_widths[0]

            # Formata profundidade mantendo alinhamento
            if is_step_multidecimal and d < 10000.0:
                dept_str = f"{d:>{w_dept}.4f}"
            else:
                dept_str = f"{d:>{w_dept}.2f}"

            row_parts = [dept_str]

            for col_i, col_array in enumerate(data_logs, start=1):
                val = col_array[row_idx]
                w_col = col_widths[col_i]

                # Tratar valores nulos (NaN ou flags -999, -999.25, -9999.25)
                if np.isnan(val) or (null_val is not None and abs(val - null_val) < 1e-3) or val in (-999.0, -999.25, -9999.25):
                    row_parts.append(f"{-999.25:>{w_col}.2f}")
                else:
                    val_str = f"{val:.6g}"
                    row_parts.append(f"{val_str:>{w_col}}")

            f.write(",".join(row_parts) + "\n")

    logger.info(f"✓ CSV gerado com sucesso: {output_csv_path}")
    return True


def fluxo_transformar_las_para_csv(base_dir: Path):
    """Fluxo interativo da Opção 3: Transformar arquivos LAS unificados em CSVs no padrão exemplo_csv.csv."""
    las_output_dir = base_dir / "las_output"
    csv_output_dir = base_dir / "csv_output"

    if not las_output_dir.exists():
        print(f"\n[AVISO] A pasta '{las_output_dir}' ainda não existe. Execute primeiro a opção [1] para converter arquivos DLIS.")
        return

    subpastas = sorted([p for p in las_output_dir.iterdir() if p.is_dir()])
    if not subpastas:
        print(f"\n[AVISO] Nenhuma subpasta encontrada em '{las_output_dir}'.")
        return

    print("\n" + "=" * 70)
    print("         TRANSFORMAR LAS PARA CSV (PADRÃO TABULAR EXEMPLO)")
    print("=" * 70)

    opcoes_escopo = [
        questionary.Choice(
            title="1) Selecionar o arquivo .las unificado de uma subpasta de poço específica",
            value="subpasta"
        ),
        questionary.Choice(
            title="2) Selecionar todos os arquivos .las unificados de todas as pastas de poço",
            value="todas"
        )
    ]

    escopo = questionary.select("Escolha como deseja transformar os arquivos LAS:", choices=opcoes_escopo).ask()
    if not escopo:
        return

    arquivos_para_processar = []

    if escopo == "subpasta":
        opcoes_sub = []
        for p in subpastas:
            unif_file = p / f"{p.name}_UNIFICADO.las"
            status = "✓ Possui UNIFICADO" if unif_file.exists() else "⚠️  Pendente unificação"
            opcoes_sub.append(questionary.Choice(title=f"Subpasta {p.name}/ ({status})", value=p))

        sub_escolhida = questionary.select("Escolha qual subpasta de poço deseja processar:", choices=opcoes_sub).ask()
        if not sub_escolhida:
            return

        unif_path = sub_escolhida / f"{sub_escolhida.name}_UNIFICADO.las"

        if not unif_path.exists():
            print(f"\n[AVISO] A subpasta '{sub_escolhida.name}' ainda não possui o arquivo '{unif_path.name}'.")
            deseja_unificar = questionary.confirm(
                f"Deseja gerar o arquivo '{unif_path.name}' unificando as corridas desta subpasta agora?",
                default=True
            ).ask()

            if not deseja_unificar:
                print("Operação cancelada.")
                return

            arqs_sub = sorted([a for a in sub_escolhida.glob("*.las") if not a.name.endswith("_UNIFICADO.las")])
            if not arqs_sub:
                print(f"[ERRO] Nenhum arquivo .las encontrado em '{sub_escolhida}'.")
                return

            sucesso_unif = unificar_conjunto_arquivos_las(
                arquivos_las=arqs_sub,
                out_filepath=unif_path,
                permitir_sufixo_numerico=True,
                preencher_gaps=True,
                formato_exemplo=True
            )
            if not sucesso_unif or not unif_path.exists():
                print(f"[ERRO] Falha ao unificar os arquivos de '{sub_escolhida.name}'.")
                return

        arquivos_para_processar.append(unif_path)

    elif escopo == "todas":
        print("\nVerificando subpastas de poços em './las_output/'...")
        pendentes = []
        existentes = []

        for p in subpastas:
            unif_file = p / f"{p.name}_UNIFICADO.las"
            if unif_file.exists():
                existentes.append(unif_file)
            else:
                pendentes.append(p)

        print(f"\nArquivos .las unificados já existentes ({len(existentes)}):")
        for f in existentes:
            print(f"  • {f.parent.name}: {f.name}")

        if pendentes:
            print(f"\nPoços pendentes de unificação ({len(pendentes)}):")
            for p in pendentes:
                qtd_las = len(list(p.glob("*.las")))
                print(f"  • {p.name}: {qtd_las} arquivos .las em {p}")

            deseja_unificar_pendentes = questionary.confirm(
                f"Deseja unificar automaticamente os {len(pendentes)} poço(s) pendente(s) antes de gerar os CSVs?",
                default=True
            ).ask()

            if deseja_unificar_pendentes:
                for p in pendentes:
                    arqs = sorted([a for a in p.glob("*.las") if not a.name.endswith("_UNIFICADO.las")])
                    if not arqs:
                        continue
                    out_f = p / f"{p.name}_UNIFICADO.las"
                    print(f"\nUnificando subpasta '{p.name}'...")
                    sucesso = unificar_conjunto_arquivos_las(
                        arquivos_las=arqs,
                        out_filepath=out_f,
                        permitir_sufixo_numerico=True,
                        preencher_gaps=True,
                        formato_exemplo=True
                    )
                    if sucesso and out_f.exists():
                        existentes.append(out_f)

        arquivos_para_processar = existentes

    if not arquivos_para_processar:
        print("\nNenhum arquivo .las unificado disponível para transformação.")
        return

    csv_output_dir.mkdir(parents=True, exist_ok=True)
    print("\n" + "-" * 70)
    print(f"Iniciando transformação de {len(arquivos_para_processar)} arquivo(s) LAS para CSV...")
    print(f"Diretório de destino: {csv_output_dir}")
    print("-" * 70)

    sucessos = []
    falhas = []

    for las_file in arquivos_para_processar:
        csv_name = f"{las_file.stem}.csv"
        csv_path = csv_output_dir / csv_name
        ok = converter_las_para_csv(las_file, csv_path)
        if ok:
            sucessos.append(csv_path)
        else:
            falhas.append(las_file.name)

    print("\n" + "=" * 70)
    print("RESUMO DA TRANSFORMAÇÃO DE LAS PARA CSV:")
    print(f"Total de arquivos convertidos: {len(sucessos)}")
    print(f"Diretório de saída:            {csv_output_dir}")
    if sucessos:
        print("\nArquivos CSV gerados com sucesso:")
        for s in sucessos:
            tamanho_kb = s.stat().st_size / 1024
            print(f"  ✓ {s.name} ({tamanho_kb:.1f} KB) -> {s}")
    if falhas:
        print(f"\nFalhas ({len(falhas)}):")
        for f in falhas:
            print(f"  ✗ {f}")
    print("=" * 70 + "\n")


# ==============================================================================
# MENU PRINCIPAL E EXECUÇÃO
# ==============================================================================

def exibir_menu_principal() -> str:
    """
    Exibe o menu principal com as opções:
      [1] Converter de DLIS para LAS
      [2] Unificar arquivos LAS
      [3] Transformar LAS para CSV
    """
    print("\n" + "=" * 70)
    print("         SISTEMA DE CONVERSÃO PETROFÍSICA (DLIS -> LAS 2.0)")
    print("=" * 70)
    print("  [1] Converter de DLIS para LAS")
    print("  [2] Unificar arquivos LAS")
    print("  [3] Transformar LAS para CSV")
    print("=" * 70)

    while True:
        try:
            escolha = input("\nDigite o número da opção desejada e pressione Enter: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nOperação cancelada pelo usuário.")
            sys.exit(0)

        if escolha in ("1", "2", "3"):
            return escolha
        elif escolha in ("0", "q", "sair"):
            print("\nEncerrando o programa.")
            sys.exit(0)
        else:
            print("Opção inválida! Por favor, digite 1, 2 ou 3 e pressione Enter.")


def main():
    base_dir = Path(__file__).resolve().parent
    output_dir = base_dir / "las_output"

    # 1. Exibe o menu principal
    opcao = exibir_menu_principal()

    if opcao == "1":
        arquivos_dlis = sorted(base_dir.glob("*.dlis"))
        if not arquivos_dlis:
            logger.warning(f"Nenhum arquivo .dlis encontrado na pasta: {base_dir}")
            return

        print(f"\nForam encontrados {len(arquivos_dlis)} arquivos .dlis em '{base_dir.name}/'.\n")
        arquivos_escolhidos = selecionar_arquivos_dlis(arquivos_dlis)
        executar_conversao(arquivos_escolhidos, output_dir)

    elif opcao == "2":
        fluxo_unificar_arquivos_las(base_dir)

    elif opcao == "3":
        fluxo_transformar_las_para_csv(base_dir)


if __name__ == "__main__":
    try:
        main()
    except Exception as erro_fatal:
        logger.error(f"Erro inesperado durante a execução: {erro_fatal}", exc_info=True)
    finally:
        try:
            input("\nPressione ENTER para encerrar...")
        except (EOFError, KeyboardInterrupt):
            pass
