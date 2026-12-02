"""Calendar-year CVM ratios. All calculations retain fact IDs and formula versions."""
import hashlib
import json
import unicodedata
from datetime import date
from decimal import Decimal
from sqlalchemy import select
from app.models import Company, FinancialReport, FinancialFact, FinancialMetric
from app.providers.cvm import canonical

VERSION = 'cvm-calendar-v4'
# Used for NOPAT when the effective rate is distorted (tax credits, losses): IRPJ 25% + CSLL 9%.
STATUTORY_TAX = Decimal('0.34')
CODES = {
 'depreciation':('DVA','7.04.01'), 'interest':('DVA','7.08.03.01'),
 'pretax_profit':('DRE','3.07'), 'income_tax':('DRE','3.08'),
 'parent_income':('DRE','3.11.01'),
 'revenue':('DRE','3.01'), 'net_income':('DRE','3.11'),
 'operating_profit':('DRE','3.05'), 'operating_cashflow':('DFC_MI','6.01'),
 'assets':('BPA','1'), 'cash':('BPA','1.01.01'),
 'current_assets':('BPA','1.01'), 'current_liabilities':('BPP','2.01'),
 'equity':('BPP','2.03'), 'debt_short':('BPP','2.01.04'), 'debt_long':('BPP','2.02.01'),
}

def normalized(text):
    return ''.join(c for c in unicodedata.normalize('NFKD',text).lower() if not unicodedata.combining(c))

class Inputs:
    def __init__(self, db, company_id):
        company=db.get(Company,company_id)
        self.configure_codes(company)
        reports = list(db.scalars(select(FinancialReport).where(FinancialReport.company_id==company_id, FinancialReport.scope=='con',FinancialReport.period_end<=date.today()).order_by(FinancialReport.period_end,FinancialReport.version.desc(),FinancialReport.ingested_at.desc(),FinancialReport.id.desc())))
        self.reports = {}
        for report in reports:
            self.reports.setdefault(report.period_end, report)
        self.facts = {}
        for report in self.reports.values():
            self.facts[report.id] = list(db.scalars(select(FinancialFact).where(FinancialFact.report_id==report.id)))
        self.used = set()

    def configure_codes(self,company):
        self.codes=dict(CODES)
        self.bank_candidates={}
        if company and 'bancos' in normalized((company.sector or '')+' '+(company.industry or '')):
            # Bank statements have a different fixed CVM hierarchy.
            self.bank_candidates={'equity':[('BPP','2.07'),('BPP','2.08'),('BPP','2.03')],'net_income':[('DRE','3.09'),('DRE','3.11')],'parent_income':[('DRE','3.09.01'),('DRE','3.11.01')],'pretax_profit':[('DRE','3.05'),('DRE','3.07')],'income_tax':[('DRE','3.06'),('DRE','3.08')]}
            self.codes.update({'equity':('BPP','2.08'),'net_income':('DRE','3.09'),'parent_income':('DRE','3.09.01'),'pretax_profit':('DRE','3.05'),'income_tax':('DRE','3.06')})

    @classmethod
    def from_archive_reports(cls,company,records):
        """Same calculation engine for peer data; no peer positions or price collection."""
        from types import SimpleNamespace
        instance=cls.__new__(cls);instance.configure_codes(company)
        instance.reports={};instance.facts={};instance.audit_facts={};instance.used=set()
        for record in sorted(records,key=lambda r:(r['version'],r['type']=='DFP',r['content_hash']),reverse=True):
            if record['scope']!='con':continue
            end=record['period_end']
            if end in instance.reports:continue
            id=record['type']+':'+record['content_hash']
            instance.reports[end]=SimpleNamespace(id=id,version=record['version'],type=record['type'],source_url=record['source_url'],content_hash=record['content_hash'])
            facts=[]
            for raw in record['facts']:
                fact_id=hashlib.sha256((id+raw['raw_json']).encode()).hexdigest()
                data={**raw,'id':fact_id,'amount':Decimal(raw['amount']),'period_start':date.fromisoformat(raw['period_start']),'period_end':date.fromisoformat(raw['period_end'])}
                facts.append(SimpleNamespace(**data))
                instance.audit_facts[fact_id]={'report':id,'source_url':record['source_url'],'version':record['version'],'reference_date':end.isoformat(),'fact':raw}
            instance.facts[id]=facts
        return instance

    def value(self, code, end, start=None):
        report = self.reports.get(end)
        if not report:
            return None
        if code=='capex':
            return self.capex(end,start)
        statement, account = self.codes[code]
        if code in self.bank_candidates:
            accepted={'equity':['patrimonio liquido'],'net_income':['lucro/prejuizo','lucro liquido','lucro ou prejuizo liquido','consolidado do periodo'],'parent_income':['controladora'],'pretax_profit':['antes dos tributos'],'income_tax':['imposto de renda']}
            # "Lucro ... antes das participações" and "operações continuadas" are subtotals, not the net result.
            rejected={'net_income':['antes','operacoes']}.get(code,[])
            candidates=self.bank_candidates[code]
            if code=='parent_income':
                # The parent's share is the child of whichever line is the net result (3.09 or 3.11).
                parent=self.bank_net_income_account(report,end,start)
                candidates=[('DRE',parent+'.01')] if parent else []
            matches=[]
            for candidate_statement,candidate_account in candidates:
                matches.extend(f for f in self.facts[report.id] if f.statement==candidate_statement and f.account_code==candidate_account and f.period_end==end and (start is None or f.period_start==start) and normalized(f.fiscal_order)=='ultimo' and any(term in normalized(f.description) for term in accepted[code]) and not any(term in normalized(f.description) for term in rejected))
            if len(matches)!=1:return None
            self.used.add(matches[0].id)
            return matches[0].amount
        if code=='interest':
            return self.interest(end,start)
        facts = [f for f in self.facts[report.id] if f.statement==statement and f.account_code==account and f.period_end==end and (start is None or f.period_start==start) and normalized(f.fiscal_order)=='ultimo']
        if not facts and statement=='DFC_MI':
            facts = [f for f in self.facts[report.id] if f.statement=='DFC_MD' and f.account_code==account and f.period_end==end and f.period_start==start and normalized(f.fiscal_order)=='ultimo']
        if len(facts) != 1:
            return None
        # Fixed hierarchy alone is insufficient for debt in banking and alternate taxonomies.
        fact = facts[0]
        if code.startswith('debt_') and not any(word in normalized(fact.description) for word in ['emprestimo','financiamento']):
            return None
        expected={
            'depreciation':['depreciacao','amortizacao'], 'interest':['juros'], 'gross_profit':['resultado bruto','lucro bruto'],
            'revenue':['receita de venda','receitas da intermediacao','receitas de intermediacao'],
            'net_income':['lucro/prejuizo','lucro liquido','resultado liquido'],
            'parent_income':['controladora'], 'operating_profit':['antes do resultado financeiro'],
            'pretax_profit':['antes dos tributos'], 'income_tax':['imposto de renda'],
            'equity':['patrimonio liquido'], 'cash':['caixa e equivalentes'],
            'current_assets':['ativo circulante'], 'current_liabilities':['passivo circulante'],
        }
        if code in expected and not any(term in normalized(fact.description) for term in expected[code]):
            return None
        self.used.add(fact.id)
        return fact.amount

    def bank_net_income_account(self,report,end,start):
        accepted=['lucro/prejuizo','lucro liquido','lucro ou prejuizo liquido','consolidado do periodo']
        found={f.account_code for f in self.facts[report.id] if f.statement=='DRE' and f.account_code in ('3.09','3.11') and f.period_end==end and (start is None or f.period_start==start) and normalized(f.fiscal_order)=='ultimo' and any(t in normalized(f.description) for t in accepted) and not any(t in normalized(f.description) for t in ['antes','operacoes'])}
        return found.pop() if len(found)==1 else None

    def interest(self,end,start):
        """Interest from the DVA; when the company books it all under "other" (zero), DRE financial expenses."""
        report=self.reports[end]
        def single(statement,account,terms):
            facts=[f for f in self.facts[report.id] if f.statement==statement and f.account_code==account and f.period_end==end and (start is None or f.period_start==start) and normalized(f.fiscal_order)=='ultimo' and any(t in normalized(f.description) for t in terms)]
            return facts[0] if len(facts)==1 else None
        fact=single('DVA','7.08.03.01',['juros'])
        if fact is None or fact.amount<=0:
            expense=single('DRE','3.06.02',['despesas financeiras'])
            if expense is not None and expense.amount<0:
                self.used.add(expense.id)
                return -expense.amount
        if fact is None:
            return None
        self.used.add(fact.id)
        return fact.amount

    def capex(self,end,start):
        report=self.reports.get(end)
        if not report:
            return None
        candidates=[]
        for statement in ['DFC_MI','DFC_MD']:
            candidates=[f for f in self.facts[report.id] if f.statement==statement and f.account_code.startswith('6.02.') and f.period_start==start and f.period_end==end and normalized(f.fiscal_order)=='ultimo' and (any(x in normalized(f.description) for x in ['aquisic','adico','compras','aplicacao no','aplicacoes no']) or normalized(f.description).strip(' .') in {'imobilizado','intangivel','ativo imobilizado','ativo intangivel','imobilizado e intangivel','investimentos em imobilizado','investimentos em intangivel'}) and any(x in normalized(f.description) for x in ['imobiliz','intangiv']) and not any(x in normalized(f.description) for x in ['alienac','venda','empresas','controlad'])]
            if candidates:
                break
        # Prefer a matching parent to its matching children, never sum both.
        candidates=[f for f in candidates if not any(f.account_code.startswith(other.account_code+'.') for other in candidates if other.id!=f.id)]
        if not candidates or any(f.amount>0 for f in candidates):
            return None
        self.used.update(f.id for f in candidates)
        return -sum((f.amount for f in candidates),Decimal(0))

    def ytd(self, code, end):
        return self.value(code,end,date(end.year,1,1))

    def ttm(self, code, end):
        current = self.ytd(code,end)
        if (end.month,end.day)==(12,31):
            return current
        try:
            previous = end.replace(year=end.year-1)
        except ValueError:
            return None
        annual = self.ytd(code,date(end.year-1,12,31))
        prior_ytd = self.ytd(code,previous)
        return current + annual - prior_ytd if all(v is not None for v in [current,annual,prior_ytd]) else None

    def quarter(self,code,end):
        current = self.ytd(code,end)
        previous = {3:None,6:date(end.year,3,31),9:date(end.year,6,30),12:date(end.year,9,30)}.get(end.month)
        if end.month == 3 and end.day == 31:
            return current
        prior = self.ytd(code,previous) if previous else None
        return current - prior if current is not None and prior is not None else None

    def calculate(self,code,end):
        if code.endswith('_ttm') and code[:-4] in {'revenue','net_income','parent_income','operating_profit','operating_cashflow','capex','depreciation','interest'}:
            return self.ttm(code[:-4],end)
        if code.endswith('_quarter'):
            return self.quarter(code[:-8],end)
        if code=='ebitda_ttm':
            ebit=self.ttm('operating_profit',end)
            depreciation=self.ttm('depreciation',end)
            return ebit-depreciation if ebit is not None and depreciation is not None and depreciation<=0 else None
        if code=='fcf_ttm':
            cash=self.ttm('operating_cashflow',end)
            capex=self.ttm('capex',end)
            return cash-capex if cash is not None and capex is not None else None
        if code in {'fcf_margin','net_debt_ebitda','interest_coverage','roic'}:
            if code=='fcf_margin': numerator,denominator=self.calculate('fcf_ttm',end),self.ttm('revenue',end)
            elif code=='net_debt_ebitda': numerator,denominator=self.calculate('net_debt',end),self.calculate('ebitda_ttm',end)
            elif code=='interest_coverage': numerator,denominator=self.ttm('operating_profit',end),self.ttm('interest',end)
            else:
                ebit=self.ttm('operating_profit',end)
                pretax=self.ttm('pretax_profit',end)
                tax=self.ttm('income_tax',end)
                rate=-tax/pretax if tax is not None and pretax is not None and pretax>0 else None
                if rate is None or not 0<=rate<=1:
                    # Deferred-tax credits or losses distort the effective rate; use the statutory one.
                    rate=STATUTORY_TAX
                numerator=ebit*(1-rate) if ebit is not None else None
                def capital(period):
                    parts=[self.value(k,period) for k in ['equity','debt_short','debt_long','cash']]
                    return parts[0]+parts[1]+parts[2]-parts[3] if all(p is not None for p in parts) else None
                current,prior=capital(end),capital(end.replace(year=end.year-1))
                denominator=(current+prior)/2 if current is not None and prior is not None and current>0 and prior>0 else None
            return numerator/denominator if numerator is not None and denominator is not None and denominator>0 else None
        if code in {'assets','equity','cash','current_assets','current_liabilities'}:
            return self.value(code,end)
        if code=='net_debt':
            short,long,cash = (self.value(c,end) for c in ['debt_short','debt_long','cash'])
            return short+long-cash if all(v is not None for v in [short,long,cash]) else None
        if code in {'roe','net_margin','current_ratio','cash_conversion','equity_ratio','net_debt_operating_profit'}:
            if code=='roe':
                income=self.ttm('net_income',end)
                current=self.value('equity',end)
                prior=self.value('equity',end.replace(year=end.year-1))
                numerator,denominator=income, (current+prior)/2 if current is not None and prior is not None and current>0 and prior>0 else None
            elif code=='net_margin': numerator,denominator=self.ttm('net_income',end),self.ttm('revenue',end)
            elif code=='current_ratio': numerator,denominator=self.value('current_assets',end),self.value('current_liabilities',end)
            elif code=='cash_conversion': numerator,denominator=self.ttm('operating_cashflow',end),self.ttm('net_income',end)
            elif code=='equity_ratio': numerator,denominator=self.value('equity',end),self.value('assets',end)
            else: numerator,denominator=self.calculate('net_debt',end),self.ttm('operating_profit',end)
            return numerator/denominator if numerator is not None and denominator is not None and denominator>0 else None
        if code in {'revenue_growth','income_growth'}:
            name='revenue' if code=='revenue_growth' else 'net_income'
            current=self.ttm(name,end)
            previous=self.ttm(name,end.replace(year=end.year-1))
            return current/previous-1 if current is not None and previous is not None and previous>0 else None
        return None

METRICS = ['parent_income_ttm','capex_ttm','depreciation_ttm','interest_ttm','ebitda_ttm','fcf_ttm','fcf_margin','net_debt_ebitda','interest_coverage','roic','revenue_ttm','net_income_ttm','operating_profit_ttm','operating_cashflow_ttm','revenue_quarter','net_income_quarter','assets','equity','cash','current_assets','current_liabilities','net_debt','roe','net_margin','current_ratio','cash_conversion','equity_ratio','net_debt_operating_profit','revenue_growth','income_growth']
FORMULAS = {
 'ebitda_ttm':'Resultado antes do resultado financeiro/tributos TTM menos D&A negativa da DVA TTM. Calculado, não EBITDA ajustado divulgado.',
 'fcf_ttm':'Caixa operacional TTM menos aquisições de imobilizado/intangível identificadas na DFC. Não inclui aquisições de empresas.',
 'fcf_margin':'Fluxo de caixa livre calculado TTM / receita TTM positiva',
 'net_debt_ebitda':'Dívida financeira líquida / EBITDA calculado TTM positivo; arrendamentos não incluídos automaticamente',
 'interest_coverage':'Resultado operacional TTM / juros positivos de remuneração de capitais de terceiros na DVA TTM (ou despesas financeiras da DRE quando a DVA não separa juros)',
 'roic':'NOPAT (EBIT TTM após taxa efetiva de tributos, ou 34% quando a efetiva fica fora de 0 a 100%) / capital financeiro médio (PL + empréstimos/financiamentos - caixa), atual e 12 meses antes, positivo. Não inclui automaticamente arrendamentos.',
 'parent_income_ttm':'Lucro TTM atribuído aos sócios da controladora',
 'capex_ttm':'Saídas de caixa de aquisições/adições ao imobilizado e intangível identificadas na DFC, normalizadas como positivas, sem somar conta pai com filha',
 'depreciation_ttm':'Depreciação, amortização e exaustão TTM da DVA, preservando sinal original',
 'interest_ttm':'Juros de remuneração dos capitais de terceiros TTM na DVA; despesas financeiras da DRE quando a DVA registra juros zerados',
 'roe':'Lucro líquido TTM / média do patrimônio líquido atual e de 12 meses antes; ambos positivos',
 'net_margin':'Lucro líquido TTM / receita TTM positiva',
 'cash_conversion':'Fluxo de caixa operacional TTM / lucro líquido TTM positivo',
 'net_debt':'Empréstimos e financiamentos de curto e longo prazo menos caixa e equivalentes; não inclui automaticamente arrendamentos',
 'net_debt_operating_profit':'Dívida líquida / resultado operacional TTM positivo; não é dívida líquida/EBITDA',
 'current_ratio':'Ativo circulante / passivo circulante positivo',
 'equity_ratio':'Patrimônio líquido / ativo total positivo',
 'revenue_growth':'Receita TTM / receita TTM de 12 meses antes - 1, base anterior positiva',
 'income_growth':'Lucro TTM / lucro TTM de 12 meses antes - 1, base anterior positiva',
}

def recalculate(db, company_id):
    inputs = Inputs(db,company_id)
    created=0
    for end in sorted(inputs.reports):
        # Calendar fiscal periods only: arbitrary fiscal years are not treated as Jan-Dec.
        if (end.month,end.day) not in {(3,31),(6,30),(9,30),(12,31)}:
            continue
        for code in METRICS:
            inputs.used=set()
            value=inputs.calculate(code,end)
            if value is not None:
                value=value.quantize(Decimal('0.00000001'))
            formula = FORMULAS.get(code, 'Fluxo em R$: anual completo ou YTD atual + anual anterior - YTD anterior' if code.endswith('_ttm') else 'Trimestre isolado: YTD atual menos YTD anterior no mesmo exercício' if code.endswith('_quarter') else 'Estoque em R$ na data-base consolidada')
            payload={'fact_ids':sorted(inputs.used),'formula':formula,'scope':'con','value':str(value) if value is not None else None,'reference_report_id':inputs.reports[end].id}
            encoded=canonical(payload)
            fingerprint=hashlib.sha256(encoded.encode()).hexdigest()
            existing=db.scalar(select(FinancialMetric.id).where(FinancialMetric.company_id==company_id,FinancialMetric.period_end==end,FinancialMetric.metric_code==code,FinancialMetric.calculation_version==VERSION,FinancialMetric.input_hash==fingerprint))
            if existing:
                continue
            db.add(FinancialMetric(company_id=company_id,period_end=end,metric_code=code,value=value,calculation_version=VERSION,input_hash=fingerprint,inputs_json=encoded,quality='valid' if value is not None else 'insufficient',explanation=formula if value is not None else 'Dados consolidados/calendário ausentes ou denominador não aplicável. '+formula))
            created += 1
    db.commit()
    return created
