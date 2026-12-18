"""Relatório consolidado em PDF do Fechamento de mês.

O PDF é gerado exclusivamente a partir dos metadados/documentos já
armazenados no MyXML. Nenhuma consulta é feita à SEFAZ.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fpdf import FPDF

TZ = ZoneInfo("America/Sao_Paulo")
MESES = (
    "Janeiro",
    "Fevereiro",
    "Março",
    "Abril",
    "Maio",
    "Junho",
    "Julho",
    "Agosto",
    "Setembro",
    "Outubro",
    "Novembro",
    "Dezembro",
)
TIPO_LABEL = {"nfe": "NFe", "nfse": "NFSe", "nfce": "NFCe"}
CAT_LABEL = {"recebidas": "Recebidas", "emitidas": "Emitidas", "transportadas": "Transportadas"}
LIMITE_DETALHE_PADRAO = 5000


def _txt(valor: Any, *, multi: bool = False) -> str:
    if valor is None:
        return ""
    texto = str(valor).replace("\r\n", "\n").replace("\r", "\n")
    if multi:
        linhas = [" ".join(linha.split()) for linha in texto.split("\n")]
        texto = "\n".join(linha for linha in linhas if linha)
    else:
        texto = " ".join(texto.split())
    return texto.encode("latin-1", "replace").decode("latin-1")


def _valor_float(valor: Any) -> float:
    try:
        if valor is None or valor == "":
            return 0.0
        return float(valor)
    except (TypeError, ValueError):
        return 0.0


def _fmt_moeda(valor: Any) -> str:
    numero = _valor_float(valor)
    return f"{numero:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt_data(valor: Any, *, com_hora: bool = False) -> str:
    if not valor:
        return ""
    texto = str(valor)
    try:
        dt = datetime.fromisoformat(texto.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TZ)
        dt = dt.astimezone(TZ)
        return dt.strftime("%d/%m/%Y %H:%M" if com_hora else "%d/%m/%Y")
    except ValueError:
        return texto[:16] if com_hora else texto[:10]


def _competencia(ano: int, mes: int) -> str:
    nome = MESES[mes - 1] if 1 <= mes <= 12 else str(mes)
    return f"{nome}/{ano}"


def _chave_grupo(item: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(item.get("empresa") or ""),
        str(item.get("cnpj_empresa") or ""),
        str(item.get("tipo") or ""),
        str(item.get("categoria") or ""),
    )


def agrupar_itens(itens: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Agrupa itens por empresa/tipo/categoria preservando a ordem de entrada."""
    grupos: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for item in itens:
        chave = _chave_grupo(item)
        row = item.get("row") if isinstance(item.get("row"), dict) else {}
        grupo = grupos.get(chave)
        if grupo is None:
            grupo = {
                "empresa": chave[0],
                "cnpj_empresa": chave[1],
                "tipo": chave[2],
                "categoria": chave[3],
                "total": 0,
                "com_arquivos": 0,
                "somente_metadados": 0,
                "valor_total": 0.0,
                "itens": [],
            }
            grupos[chave] = grupo
        grupo["total"] += 1
        grupo["valor_total"] += _valor_float(row.get("valor"))
        if row.get("xml_disponivel") and row.get("storage_path"):
            grupo["com_arquivos"] += 1
        else:
            grupo["somente_metadados"] += 1
        grupo["itens"].append(item)
    for grupo in grupos.values():
        grupo["valor_total"] = round(grupo["valor_total"], 2)
    return list(grupos.values())


def resumir_itens(itens: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Retorna o resumo sem a lista de itens de cada grupo."""
    return [
        {chave: valor for chave, valor in grupo.items() if chave != "itens"}
        for grupo in agrupar_itens(itens)
    ]


def _participante(row: dict[str, Any], categoria: str) -> str:
    if categoria == "emitidas":
        nome = row.get("destinatario_nome")
        documento = row.get("destinatario_cnpj")
    else:
        nome = row.get("emitente_nome")
        documento = row.get("emitente_cnpj")
    if not nome and not documento:
        nome = row.get("emitente_nome") or row.get("destinatario_nome") or ""
        documento = row.get("emitente_cnpj") or row.get("destinatario_cnpj") or ""
    partes = [str(parte) for parte in (nome, documento) if parte]
    return "\n".join(partes)


def _numero_serie(row: dict[str, Any]) -> str:
    numero = str(row.get("numero") or "")
    serie = str(row.get("serie") or "")
    if numero and serie:
        return f"{numero}/{serie}"
    return numero or serie


def _linha_detalhe(item: dict[str, Any]) -> list[str]:
    row = item.get("row") if isinstance(item.get("row"), dict) else {}
    categoria = str(item.get("categoria") or "")
    return [
        _numero_serie(row),
        str(row.get("document_key") or ""),
        _fmt_data(row.get("emitida_em")),
        _participante(row, categoria),
        _fmt_moeda(row.get("valor")) if row.get("valor") not in (None, "") else "",
        str(row.get("situacao") or ""),
        str(item.get("arquivo") or ""),
        str(item.get("pdf") or ""),
    ]


class _RelatorioFechamentoPDF(FPDF):
    titulo_cabecalho = "Relatório de Fechamento Mensal"
    subtitulo_cabecalho = ""
    gerado_em_texto = ""

    def header(self) -> None:
        if self.page_no() == 1:
            return
        self.set_font("Helvetica", "B", 8)
        self.set_text_color(242, 101, 34)
        self.set_xy(self.l_margin, 8)
        self.cell(120, 5, _txt(self.titulo_cabecalho), align="L")
        self.set_font("Helvetica", "", 8)
        self.set_text_color(105, 105, 105)
        self.set_xy(self.w - self.r_margin - 150, 8)
        self.cell(150, 5, _txt(self.subtitulo_cabecalho), align="R")
        self.set_draw_color(229, 231, 235)
        self.line(self.l_margin, 15, self.w - self.r_margin, 15)
        self.set_y(19)

    def footer(self) -> None:
        self.set_y(-12)
        self.set_draw_color(229, 231, 235)
        self.line(self.l_margin, self.get_y() - 2, self.w - self.r_margin, self.get_y() - 2)
        self.set_font("Helvetica", "", 7)
        self.set_text_color(120, 120, 120)
        self.set_x(self.l_margin)
        self.cell(160, 4, _txt(f"Gerado por MyXML em {self.gerado_em_texto}"), align="L")
        self.set_x(self.w - self.r_margin - 60)
        self.cell(60, 4, _txt(f"Página {self.page_no()}/{{nb}}"), align="R")


def _limite_y(pdf: _RelatorioFechamentoPDF) -> float:
    return pdf.h - max(pdf.b_margin + 8, 15)


def _garantir_espaco(pdf: _RelatorioFechamentoPDF, altura: float) -> None:
    if pdf.get_y() + altura > _limite_y(pdf):
        pdf.add_page()


def _titulo_secao(pdf: _RelatorioFechamentoPDF, texto: str, *, tamanho: int = 11, cinza: bool = False) -> None:
    _garantir_espaco(pdf, 12)
    pdf.set_font("Helvetica", "B", tamanho)
    pdf.set_text_color(17, 24, 39)
    if cinza:
        pdf.set_text_color(75, 75, 75)
    pdf.set_xy(pdf.l_margin, pdf.get_y())
    pdf.cell(0, 6, _txt(texto), align="L")
    pdf.set_xy(pdf.l_margin, pdf.get_y() + 6.5)


def _paragrafo(pdf: _RelatorioFechamentoPDF, texto: str, *, tamanho: int = 8, cor: tuple[int, int, int] = (75, 75, 75)) -> None:
    _garantir_espaco(pdf, 7)
    pdf.set_font("Helvetica", "", tamanho)
    pdf.set_text_color(*cor)
    pdf.set_xy(pdf.l_margin, pdf.get_y())
    pdf.multi_cell(pdf.w - pdf.l_margin - pdf.r_margin, 4.2, _txt(texto, multi=True), align="L")
    pdf.set_xy(pdf.l_margin, pdf.get_y() + 2)


def _desenhar_cabecalho_tabela(pdf: _RelatorioFechamentoPDF, headers: list[str], widths: list[float]) -> None:
    y = pdf.get_y()
    pdf.set_font("Helvetica", "B", 7.5)
    pdf.set_fill_color(242, 101, 34)
    pdf.set_text_color(255, 255, 255)
    pdf.set_draw_color(229, 231, 235)
    x = pdf.l_margin
    for titulo, largura in zip(headers, widths):
        pdf.set_xy(x, y)
        pdf.cell(largura, 8, _txt(titulo), border=1, fill=True, align="C")
        x += largura
    pdf.set_xy(pdf.l_margin, y + 8)


def _desenhar_tabela(
    pdf: _RelatorioFechamentoPDF,
    headers: list[str],
    rows: list[list[str]],
    widths: list[float],
    *,
    aligns: list[str] | None = None,
    font_size: float = 7.5,
) -> None:
    aligns = aligns or ["L"] * len(widths)
    line_h = 3.4
    min_h = 6.0
    limite = _limite_y(pdf)

    if pdf.get_y() + 12 > limite:
        pdf.add_page()
    _desenhar_cabecalho_tabela(pdf, headers, widths)
    pdf.set_font("Helvetica", "", font_size)

    for indice, row in enumerate(rows):
        normalizadas = [_txt(celula, multi="\n" in str(celula or "")) for celula in row]
        todas_linhas: list[list[str]] = []
        max_linhas = 1
        for valor, largura in zip(normalizadas, widths):
            linhas = pdf.multi_cell(largura - 2, line_h, valor, dry_run=True, output="LINES") if valor else [""]
            linhas = list(linhas) if linhas else [""]
            todas_linhas.append(linhas)
            max_linhas = max(max_linhas, len(linhas))
        row_h = max(min_h, max_linhas * line_h + 1.8)
        if pdf.get_y() + row_h > limite:
            pdf.add_page()
            _desenhar_cabecalho_tabela(pdf, headers, widths)
            pdf.set_font("Helvetica", "", font_size)
        x = pdf.l_margin
        y = pdf.get_y()
        preencher = indice % 2 == 0
        pdf.set_fill_color(255, 247, 242)
        pdf.set_text_color(17, 24, 39)
        pdf.set_draw_color(229, 231, 235)
        for linhas, largura, align in zip(todas_linhas, widths, aligns):
            pdf.rect(x, y, largura, row_h, style="DF" if preencher else "D")
            for linha_idx, linha in enumerate(linhas):
                pdf.set_xy(x + 1, y + 0.9 + linha_idx * line_h)
                pdf.cell(largura - 2, line_h, linha, align=align)
            x += largura
        pdf.set_xy(pdf.l_margin, y + row_h)


def _desenhar_capa(
    pdf: _RelatorioFechamentoPDF,
    *,
    ano: int,
    mes: int,
    itens: list[dict[str, Any]],
    grupos: list[dict[str, Any]],
    gerado_em_texto: str,
    fora_retencao: bool,
    limite_detalhe: int,
) -> None:
    pdf.add_page()
    pdf.set_fill_color(242, 101, 34)
    pdf.rect(0, 0, pdf.w, 34, "F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_xy(12, 7)
    pdf.cell(0, 5, "MYXML", align="L")
    pdf.set_font("Helvetica", "B", 20)
    pdf.set_xy(12, 14)
    pdf.cell(0, 10, _txt("Relatório de Fechamento Mensal"), align="L")

    pdf.set_text_color(17, 24, 39)
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_xy(12, 43)
    pdf.cell(0, 8, _txt(f"Competência: {_competencia(ano, mes)}"), align="L")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(90, 90, 90)
    pdf.set_xy(12, 53)
    pdf.cell(0, 5, _txt(f"Gerado em {gerado_em_texto}"), align="L")

    total_docs = len(itens)
    com_arquivos = sum(1 for item in itens if (item.get("row") or {}).get("xml_disponivel") and (item.get("row") or {}).get("storage_path"))
    somente_metadados = total_docs - com_arquivos
    valor_total = sum(_valor_float((item.get("row") or {}).get("valor")) for item in itens)

    usable = pdf.w - pdf.l_margin - pdf.r_margin
    gap = 4.0
    card_w = (usable - gap * 3) / 4
    cards = [
        ("Documentos", str(total_docs)),
        ("Com arquivo", str(com_arquivos)),
        ("Somente metadados", str(somente_metadados)),
        ("Valor total (R$)", _fmt_moeda(valor_total)),
    ]
    y_cards = 66.0
    for indice, (rotulo, valor) in enumerate(cards):
        x = pdf.l_margin + indice * (card_w + gap)
        pdf.set_fill_color(255, 247, 242)
        pdf.set_draw_color(242, 101, 34)
        pdf.rect(x, y_cards, card_w, 24, "DF")
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_text_color(95, 95, 95)
        pdf.set_xy(x + 3, y_cards + 3)
        pdf.cell(card_w - 6, 4, _txt(rotulo), align="L")
        pdf.set_font("Helvetica", "B", 14)
        pdf.set_text_color(17, 24, 39)
        pdf.set_xy(x + 3, y_cards + 10)
        pdf.cell(card_w - 6, 8, _txt(valor), align="L")

    empresas = list(dict.fromkeys((g["empresa"], g["cnpj_empresa"]) for g in grupos))
    tipos = list(dict.fromkeys((g["tipo"], g["categoria"]) for g in grupos))
    col_w = (usable - 8) / 2
    y_info = 102.0
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(17, 24, 39)
    pdf.set_xy(pdf.l_margin, y_info)
    pdf.cell(col_w, 5, "Empresas", align="L")
    pdf.set_xy(pdf.l_margin + col_w + 8, y_info)
    pdf.cell(col_w, 5, "Tipos e categorias", align="L")

    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_text_color(60, 60, 60)
    linhas_empresas = []
    for empresa, cnpj in empresas[:8]:
        linhas_empresas.append(f"- {empresa}" + (f" - {cnpj}" if cnpj else ""))
    if len(empresas) > 8:
        linhas_empresas.append(f"e mais {len(empresas) - 8} empresa(s).")
    if not linhas_empresas:
        linhas_empresas = ["Nenhum documento encontrado no período."]
    pdf.set_xy(pdf.l_margin, y_info + 7)
    pdf.multi_cell(col_w, 4.5, _txt("\n".join(linhas_empresas), multi=True), align="L")

    linhas_tipos = []
    for tipo, categoria in tipos:
        linhas_tipos.append(f"- {TIPO_LABEL.get(tipo, tipo)} / {CAT_LABEL.get(categoria, categoria)}")
    if not linhas_tipos:
        linhas_tipos = ["Nenhum tipo selecionado com documentos."]
    pdf.set_xy(pdf.l_margin + col_w + 8, y_info + 7)
    pdf.multi_cell(col_w, 4.5, _txt("\n".join(linhas_tipos), multi=True), align="L")

    notas = [
        "Este relatório usa apenas documentos já armazenados no MyXML. Nenhuma consulta à SEFAZ foi realizada.",
        "O pacote do fechamento também contém o relatório em XLSX e, quando disponível/solicitado, XML e DANFEs em PDF.",
    ]
    if fora_retencao:
        notas.append(
            "Mês fora da retenção de 100 dias: XML e DANFEs podem não estar disponíveis; os metadados foram preservados."
        )
    if limite_detalhe > 0 and total_docs > limite_detalhe:
        notas.append(
            f"O detalhamento deste PDF foi limitado aos primeiros {limite_detalhe} documentos. "
            "A lista completa está no relatório XLSX."
        )
    pdf.set_font("Helvetica", "", 7.5)
    texto_notas = _txt("\n".join(notas), multi=True)
    linhas_notas = list(pdf.multi_cell(usable - 6, 4, texto_notas, dry_run=True, output="LINES")) or [""]
    altura_notas = 12 + len(linhas_notas) * 4
    y_notas = max(pdf.get_y() + 8, 135.0)
    if y_notas + altura_notas > pdf.h - 14:
        y_notas = max(20.0, pdf.h - 14 - altura_notas)
    pdf.set_draw_color(229, 231, 235)
    pdf.set_fill_color(249, 250, 251)
    pdf.rect(pdf.l_margin, y_notas, usable, altura_notas, "DF")
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_text_color(75, 75, 75)
    pdf.set_xy(pdf.l_margin + 3, y_notas + 3)
    pdf.cell(0, 4, "Observações", align="L")
    pdf.set_font("Helvetica", "", 7.5)
    pdf.set_text_color(85, 85, 85)
    pdf.set_xy(pdf.l_margin + 3, y_notas + 9)
    pdf.multi_cell(usable - 6, 4, texto_notas, align="L")


def _desenhar_resumo(
    pdf: _RelatorioFechamentoPDF,
    grupos: list[dict[str, Any]],
) -> None:
    pdf.add_page()
    _titulo_secao(pdf, "Resumo por empresa, tipo e categoria")
    if not grupos:
        _paragrafo(pdf, "Nenhum documento encontrado no período selecionado.")
        return
    headers = [
        "Empresa",
        "CNPJ",
        "Tipo",
        "Categoria",
        "Total",
        "Com arquivo",
        "Metadados",
        "Valor (R$)",
    ]
    widths = [70, 34, 22, 28, 22, 28, 28, 45]
    rows = [
        [
            grupo["empresa"],
            grupo["cnpj_empresa"],
            TIPO_LABEL.get(grupo["tipo"], grupo["tipo"]),
            CAT_LABEL.get(grupo["categoria"], grupo["categoria"]),
            str(grupo["total"]),
            str(grupo["com_arquivos"]),
            str(grupo["somente_metadados"]),
            _fmt_moeda(grupo["valor_total"]),
        ]
        for grupo in grupos
    ]
    _desenhar_tabela(
        pdf,
        headers,
        rows,
        widths,
        aligns=["L", "L", "L", "L", "R", "R", "R", "R"],
    )
    total_docs = sum(grupo["total"] for grupo in grupos)
    total_arquivos = sum(grupo["com_arquivos"] for grupo in grupos)
    total_meta = sum(grupo["somente_metadados"] for grupo in grupos)
    total_valor = sum(_valor_float(grupo["valor_total"]) for grupo in grupos)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_text_color(17, 24, 39)
    pdf.set_xy(pdf.l_margin, pdf.get_y() + 3)
    pdf.cell(
        0,
        5,
        _txt(
            f"Total geral: {total_docs} documento(s) | {total_arquivos} com arquivo | "
            f"{total_meta} somente metadados | Valor total R$ {_fmt_moeda(total_valor)}"
        ),
        align="L",
    )
    pdf.set_xy(pdf.l_margin, pdf.get_y() + 8)


def _desenhar_detalhamento(
    pdf: _RelatorioFechamentoPDF,
    grupos: list[dict[str, Any]],
    *,
    total_itens: int,
    limite_detalhe: int,
) -> None:
    _garantir_espaco(pdf, 20)
    _titulo_secao(pdf, "Detalhamento dos documentos")
    if not grupos:
        _paragrafo(pdf, "Nenhum documento encontrado no período selecionado.")
        return

    limite = max(int(limite_detalhe or 0), 0)
    if total_itens > limite:
        _paragrafo(
            pdf,
            f"Exibindo os primeiros {limite} de {total_itens} documento(s). "
            "A lista completa está no relatório XLSX.",
            cor=(160, 80, 20),
        )

    headers = [
        "Número/Série",
        "Chave de acesso",
        "Emissão",
        "Participante",
        "Valor (R$)",
        "Situação",
        "Arquivo",
        "PDF",
    ]
    widths = [22, 58, 20, 68, 22, 22, 37, 28]
    detalhados = 0
    for grupo in grupos:
        if limite <= 0 or detalhados >= limite:
            break
        itens_grupo = grupo["itens"][: limite - detalhados]
        if not itens_grupo:
            continue
        _garantir_espaco(pdf, 30)
        titulo = (
            f"{grupo['empresa']} - {TIPO_LABEL.get(grupo['tipo'], grupo['tipo'])} / "
            f"{CAT_LABEL.get(grupo['categoria'], grupo['categoria'])} "
            f"({len(itens_grupo)} de {grupo['total']} documento(s))"
        )
        _titulo_secao(pdf, titulo, tamanho=9, cinza=True)
        rows = [_linha_detalhe(item) for item in itens_grupo]
        _desenhar_tabela(
            pdf,
            headers,
            rows,
            widths,
            aligns=["L", "L", "L", "L", "R", "L", "L", "L"],
            font_size=7.0,
        )
        detalhados += len(itens_grupo)
        pdf.set_xy(pdf.l_margin, pdf.get_y() + 4)


def montar_relatorio_pdf(
    *,
    ano: int,
    mes: int,
    itens: list[dict[str, Any]],
    fora_retencao: bool = False,
    limite_detalhe: int = LIMITE_DETALHE_PADRAO,
    gerado_em: datetime | None = None,
) -> bytes:
    """Monta o relatório consolidado do fechamento em PDF."""
    agora = gerado_em or datetime.now(TZ)
    if agora.tzinfo is None:
        agora = agora.replace(tzinfo=TZ)
    agora = agora.astimezone(TZ)
    gerado_em_texto = agora.strftime("%d/%m/%Y %H:%M")
    grupos = agrupar_itens(itens)

    pdf = _RelatorioFechamentoPDF(orientation="L", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=False)
    pdf.set_margins(10, 10, 10)
    pdf.alias_nb_pages()
    pdf.set_title("Relatório de Fechamento Mensal")
    pdf.set_author("MyXML")
    pdf.titulo_cabecalho = "Relatório de Fechamento Mensal"
    pdf.subtitulo_cabecalho = f"{_competencia(ano, mes)} - {gerado_em_texto}"
    pdf.gerado_em_texto = gerado_em_texto

    _desenhar_capa(
        pdf,
        ano=ano,
        mes=mes,
        itens=itens,
        grupos=grupos,
        gerado_em_texto=gerado_em_texto,
        fora_retencao=fora_retencao,
        limite_detalhe=limite_detalhe,
    )
    _desenhar_resumo(pdf, grupos)
    _desenhar_detalhamento(
        pdf,
        grupos,
        total_itens=len(itens),
        limite_detalhe=limite_detalhe,
    )
    return bytes(pdf.output())
