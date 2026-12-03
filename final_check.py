import os, yaml

root = 'K:\\stock\\gitee\\tradeagent-new\\tradingagents-rebuild'

class_map = {
    'sentiment_analyst': 'SentimentAnalyst',
    'news_analyst': 'NewsAnalyst',
    'fundamentals_analyst': 'FundamentalsAnalyst',
    'research_manager': 'ResearchManager',
    'trader': 'Trader',
    'risk_manager': 'RiskManager',
}

for name, cls_name in class_map.items():
    mod = __import__('tradingagents.roles.' + name, fromlist=[cls_name])
    cls = getattr(mod, cls_name)
    print('{}: template={}, consumes={}, has_analyze={}'.format(cls.role_id, cls.template, cls.consumes, hasattr(cls, 'analyze')))

# Check config
cfg = yaml.safe_load(open(os.path.join(root, 'config', 'default.yaml'), encoding='utf-8'))
for name in ['sentiment_analyst', 'news_analyst', 'fundamentals_analyst', 'research_manager', 'trader', 'risk_manager']:
    r = cfg['roles'][name]
    print('Config {}: template={}, verbose={}'.format(name, r['template'], r.get('args', {}).get('verbose')))

print('All checks passed')