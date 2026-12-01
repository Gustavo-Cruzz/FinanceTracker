"""Preliminary, editable models. Decimal strings keep configuration exact."""
from decimal import Decimal
from app.services.indicators import normalized

POINTS={
 'roe':[('-0.1','0'),('0','25'),('0.1','60'),('0.2','85'),('0.3','100')],
 'roic':[('-0.05','0'),('0','20'),('0.08','60'),('0.15','85'),('0.25','100')],
 'net_debt_ebitda':[('-2','100'),('0','100'),('1.5','85'),('3','60'),('5','20'),('7','0')],
 'interest_coverage':[('0','0'),('1','20'),('2','50'),('4','80'),('8','100')],
 'fcf_margin':[('-0.1','0'),('0','30'),('0.05','60'),('0.15','85'),('0.25','100')],
 'cash_conversion':[('0','0'),('0.5','40'),('1','75'),('1.5','100')],
 'revenue_growth':[('-0.2','0'),('0','50'),('0.05','70'),('0.15','100')],
 'income_growth':[('-0.5','0'),('0','50'),('0.1','70'),('0.3','100')],
 'price_earnings':[('0','100'),('5','100'),('10','80'),('20','50'),('40','0')],
 'ev_ebitda':[('-2','100'),('0','100'),('4','100'),('8','70'),('15','30'),('25','0')],
 'capital_ratio':[('0.08','0'),('0.11','30'),('0.15','70'),('0.20','100')],
 'default_ratio':[('0','100'),('0.02','85'),('0.04','60'),('0.07','20'),('0.10','0')],
}
LABELS={'roe':'Retorno sobre patrimônio','roic':'Retorno sobre capital financeiro investido','net_debt_ebitda':'Dívida financeira líquida / EBITDA calculado','interest_coverage':'Cobertura de juros da DVA','fcf_margin':'Margem de caixa livre calculado','cash_conversion':'Conversão de lucro em caixa','revenue_growth':'Crescimento da receita TTM','income_growth':'Crescimento do lucro TTM','price_earnings':'Preço / lucro da controladora','ev_ebitda':'Valor da firma simplificado / EBITDA','capital_ratio':'Índice de Basileia do conglomerado','default_ratio':'Inadimplência arrastada / carteira ativa (BCB)'}
GROUPS={'roe':'Rentabilidade','roic':'Rentabilidade','net_debt_ebitda':'Endividamento','interest_coverage':'Endividamento','fcf_margin':'Geração de caixa','cash_conversion':'Geração de caixa','revenue_growth':'Crescimento e estabilidade','income_growth':'Crescimento e estabilidade','price_earnings':'Valuation','ev_ebitda':'Valuation','capital_ratio':'Capital regulatório','default_ratio':'Qualidade do crédito'}
WEIGHTS={
 'industrial':{'roe':'0.125','roic':'0.125','net_debt_ebitda':'0.20','interest_coverage':'0.05','fcf_margin':'0.15','cash_conversion':'0.10','revenue_growth':'0.10','income_growth':'0.05','price_earnings':'0.05','ev_ebitda':'0.05'},
 'utilities':{'roe':'0.05','roic':'0.15','net_debt_ebitda':'0.25','interest_coverage':'0.05','fcf_margin':'0.15','cash_conversion':'0.10','revenue_growth':'0.15','price_earnings':'0.05','ev_ebitda':'0.05'},
 'banking':{'roe':'0.30','capital_ratio':'0.25','default_ratio':'0.25','income_growth':'0.15','price_earnings':'0.05'},
}

def default_rules(model):
    return {'model_version':'preliminar-v1','description':'Pesos e faixas preliminares, sem calibração estatística; análise explicável de acompanhamento.', 'criteria':[{'code':metric,'metric_code':metric,'label':LABELS[metric],'dimension':GROUPS[metric],'weight':weight,'points':POINTS[metric]} for metric,weight in WEIGHTS[model].items()]}

def select_model(company):
    sector=normalized((company.sector or '')+' / '+(company.industry or ''))
    if 'bancos' in sector or 'banco comercial' in sector:
        return 'banking'
    if any(s in sector for s in ['energia eletrica','agua e saneamento','agua e esgoto','saneamento','utilidade publica']):
        return 'utilities'
    if any(s in sector for s in ['financeir','segurador','previdencia','nao classificado']):
        return None
    return 'industrial'

def validate_rules(model,rules):
    if model not in WEIGHTS or not isinstance(rules,dict):
        raise ValueError('Modelo setorial inválido')
    version=rules.get('model_version','')
    if not isinstance(version,str) or not 1<=len(version)<=40:
        raise ValueError('Informe uma versão de até 40 caracteres')
    criteria=rules.get('criteria',[])
    if not isinstance(criteria,list) or not 1<=len(criteria)<=20:
        raise ValueError('Informe de 1 a 20 critérios')
    seen=set();total=Decimal(0)
    allowed=set(WEIGHTS[model])
    for criterion in criteria:
        if not isinstance(criterion,dict) or not {'code','metric_code','label','dimension','weight','points'}<=criterion.keys():
            raise ValueError('Critério incompleto')
        if criterion['metric_code'] not in allowed or criterion['code'] in seen or not isinstance(criterion['code'],str) or not 1<=len(criterion['code'])<=50:
            raise ValueError('Métrica incompatível com o setor ou código duplicado')
        if not all(isinstance(criterion[k],str) and 1<=len(criterion[k])<=160 for k in ['label','dimension']):
            raise ValueError('Rótulo/dimensão inválidos')
        seen.add(criterion['code'])
        weight=Decimal(str(criterion['weight']))
        if not weight.is_finite() or not 0<weight<=1 or weight.as_tuple().exponent < -6:
            raise ValueError('Pesos devem ser positivos, com até seis casas decimais')
        total+=weight
        points=criterion['points']
        if not isinstance(points,list) or not 2<=len(points)<=20:
            raise ValueError('Informe de 2 a 20 pontos por curva')
        previous=None
        for pair in points:
            if not isinstance(pair,(list,tuple)) or len(pair)!=2:
                raise ValueError('Ponto deve conter valor e nota')
            value,score=map(lambda x:Decimal(str(x)),pair)
            if not value.is_finite() or not score.is_finite() or value.copy_abs()>Decimal('1e12') or not 0<=score<=100 or (previous is not None and value<=previous):
                raise ValueError('Valores da curva devem crescer; notas devem estar entre 0 e 100')
            previous=value
    if total!=1:
        raise ValueError('A soma dos pesos deve ser exatamente 1')
    if model=='banking' and not {'capital_ratio','default_ratio'}<={c['metric_code'] for c in criteria}:
        raise ValueError('Modelo bancário deve preservar critérios de capital e crédito')
    return rules
