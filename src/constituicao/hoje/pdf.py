"""Caderno do projeto. Textos do Informativo STF, com atribuição e link original."""

from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


def caderno(volume):
    numero = volume['numero']
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=40,
        rightMargin=40,
        topMargin=110,
        bottomMargin=72,
        title=f'Leituras do Informativo STF {numero}',
        author='Constituição e o Supremo',
    )
    verde = HexColor('#0f493b')

    def moldura(canvas, doc):
        w, h = A4
        canvas.saveState()
        canvas.setFillColor(verde)
        canvas.rect(0, h - 88, w, 88, fill=1, stroke=0)
        canvas.setFillColorRGB(1, 1, 1)
        canvas.setFont('Helvetica-Bold', 10)
        canvas.drawString(46, h - 28, 'CONSTITUIÇÃO E O SUPREMO    /    LEITURAS')
        canvas.setFont('Times-Roman', 25)
        canvas.drawString(46, h - 65, f'Informativo STF {numero}')
        canvas.setFillColor(verde)
        canvas.setFont('Helvetica-Bold', 10)
        canvas.drawString(46, 46, 'Fonte: Supremo Tribunal Federal  ·  Abrir informativo original')
        canvas.linkURL(volume['pdf'], (46, 42, 355, 56), relative=0)
        canvas.setFont('Helvetica', 9)
        canvas.drawString(46, 30, 'Seleção de títulos e resumos do STF. Diagramação independente.')
        canvas.drawRightString(w - 46, 30, str(doc.page))
        canvas.restoreState()

    proc = ParagraphStyle(
        'processo',
        fontName='Helvetica-Bold',
        fontSize=10,
        textColor=verde,
        leading=14,
        keepWithNext=True,
    )
    titulo = ParagraphStyle(
        'titulo',
        fontName='Times-Bold',
        fontSize=16,
        leading=19,
        spaceBefore=5,
        spaceAfter=9,
        keepWithNext=True,
    )
    texto = ParagraphStyle('texto', fontName='Helvetica', fontSize=11, leading=16, allowOrphans=0)
    grupos = {}
    for nota in volume['notas']:
        grupos.setdefault((nota['titulo'], nota['resumo']), []).append(nota['processo'])
    corpo = []
    for (nome, resumo), processos in grupos.items():
        corpo.extend(
            [
                Paragraph(escape(' · '.join(processos)), proc),
                Paragraph(escape(nome), titulo),
                Paragraph(escape(resumo), texto),
                Spacer(1, 24),
            ]
        )
    doc.build(corpo, onFirstPage=moldura, onLaterPages=moldura)
    return buffer.getvalue()
