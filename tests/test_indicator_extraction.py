"""Account-layout variants seen in real CVM filings that used to leave indicators empty."""
from datetime import date
from decimal import Decimal
from itertools import count
from types import SimpleNamespace

from app.services.indicators import Inputs

END = date(2026, 9, 30)
PRIOR = date(2025, 9, 30)
ANNUAL = date(2025, 12, 31)
_ids = count(1)


def fact(statement, code, description, amount, end, start=None):
    return SimpleNamespace(id=next(_ids), statement=statement, account_code=code, description=description, amount=Decimal(str(amount)), period_start=start or end, period_end=end, fiscal_order='ÚLTIMO')


def inputs(sector, industry, facts_by_period):
    company = SimpleNamespace(sector=sector, industry=industry)
    instance = Inputs.__new__(Inputs)
    instance.configure_codes(company)
    instance.reports, instance.facts, instance.used = {}, {}, set()
    for end, facts in facts_by_period.items():
        instance.reports[end] = SimpleNamespace(id=end.isoformat())
        instance.facts[end.isoformat()] = facts
    return instance


def flows(end, rows):
    """YTD flows for a period: (statement, code, description, amount)."""
    return [fact(s, c, d, a, end, date(end.year, 1, 1)) for s, c, d, a in rows]


def test_bank_equity_in_2_07_and_net_income_in_3_11():
    # Banco do Brasil layout: equity at 2.07, net income at 3.11, and a 3.09 subtotal "antes das participações".
    def period(end, income, equity):
        return [fact('BPP', '2.07', 'Patrimônio Líquido Consolidado', equity, end)] + flows(end, [
            ('DRE', '3.09', 'Lucro ou Prejuízo antes das Participações e Contribuições Estatutárias', income),
            ('DRE', '3.09.01', 'Atribuído aos Sócios da Empresa Controladora', 0),
            ('DRE', '3.11', 'Lucro ou Prejuízo Líquido Consolidado do Período', income),
            ('DRE', '3.11.01', 'Atribuído aos Sócios da Empresa Controladora', income * 0.8),
        ])
    source = inputs('Financeiro', 'Intermediários Financeiros / Bancos', {END: period(END, 9, 200), PRIOR: period(PRIOR, 10, 180), ANNUAL: period(ANNUAL, 13, 190)})
    assert source.value('equity', END) == Decimal(200)
    assert source.ttm('net_income', END) == Decimal(12)
    assert source.ttm('parent_income', END) == Decimal('9.6')
    assert source.calculate('roe', END) == Decimal(12) / Decimal(190)


def test_bank_itau_layout_still_works():
    def period(end, income):
        return [
            fact('BPP', '2.07', 'Passivos sobre Ativos Não Correntes a Venda e Descontinuados', 0, end),
            fact('BPP', '2.08', 'Patrimônio Líquido Consolidado', 240, end),
        ] + flows(end, [
            ('DRE', '3.07', 'Resultado Líquido das Operações Continuadas', income),
            ('DRE', '3.09', 'Lucro/Prejuízo Consolidado do Período', income),
        ])
    source = inputs('Financeiro', 'Bancos', {END: period(END, 36)})
    assert source.value('equity', END) == Decimal(240)
    assert source.ytd('net_income', END) == Decimal(36)


def test_capex_lines_named_only_by_asset():
    # WEG: investing lines are just "Imobilizado" and "Intangível"; a sale line must not count.
    rows = [
        ('DFC_MI', '6.02.01', 'Imobilizado', -2200),
        ('DFC_MI', '6.02.02', 'Intangível', -50),
        ('DFC_MI', '6.02.03', 'Recebimento na venda de Ativo Imobilizado', 9),
    ]
    source = inputs('Bens Industriais', 'Máquinas', {END: flows(END, rows)})
    assert source.ytd('capex', END) == Decimal(2250)


def test_interest_falls_back_to_financial_expenses_when_dva_has_zero():
    # Ambev books interest under "Outras" in the DVA, leaving "Juros" at zero.
    rows = [
        ('DVA', '7.08.03.01', 'Juros', 0),
        ('DRE', '3.06.02', 'Despesas Financeiras', -3000),
    ]
    source = inputs('Consumo', 'Bebidas', {END: flows(END, rows)})
    assert source.ytd('interest', END) == Decimal(3000)
    # A company that does report interest keeps the DVA figure.
    rows = [('DVA', '7.08.03.01', 'Juros', 800), ('DRE', '3.06.02', 'Despesas Financeiras', -3000)]
    assert inputs('Consumo', 'Bebidas', {END: flows(END, rows)}).ytd('interest', END) == Decimal(800)


def test_roic_uses_statutory_rate_when_effective_rate_is_distorted():
    # A large deferred-tax credit turns the tax line positive: effective rate below zero.
    def period(end, ebit, pretax, tax):
        return [
            fact('BPP', '2.03', 'Patrimônio Líquido Consolidado', 100, end),
            fact('BPP', '2.01.04', 'Empréstimos e Financiamentos', 10, end),
            fact('BPP', '2.02.01', 'Empréstimos e Financiamentos', 60, end),
            fact('BPA', '1.01.01', 'Caixa e Equivalentes de Caixa', 10, end),
        ] + flows(end, [
            ('DRE', '3.05', 'Resultado Antes do Resultado Financeiro e dos Tributos', ebit),
            ('DRE', '3.07', 'Resultado Antes dos Tributos sobre o Lucro', pretax),
            ('DRE', '3.08', 'Imposto de Renda e Contribuição Social sobre o Lucro', tax),
        ])
    source = inputs('Utilidade Pública', 'Energia Elétrica', {END: period(END, 20, 10, 5), PRIOR: period(PRIOR, 0, 0, 0), ANNUAL: period(ANNUAL, 0, 0, 0)})
    assert source.calculate('roic', END) == Decimal(20) * (1 - Decimal('0.34')) / Decimal(160)
