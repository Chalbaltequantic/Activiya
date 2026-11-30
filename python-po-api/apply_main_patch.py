from pathlib import Path
p = Path(__file__).with_name('main.py')
s = p.read_text(encoding='utf-8')
if 'from parsers.amazon_parser import AmazonParser' not in s:
    s = s.replace('from document_reader import read_document', 'from document_reader import read_document\nfrom parsers.amazon_parser import AmazonParser')
if '"amazon": AmazonParser()' not in s:
    s = s.replace('PARSERS = {', 'PARSERS = {\n    "amazon": AmazonParser(),', 1)
if '"amazon": "Amazon Retail India Private Limited"' not in s:
    s = s.replace('TEMPLATE_NAMES = {', 'TEMPLATE_NAMES = {\n    "amazon": "Amazon Retail India Private Limited",', 1)
# Add score only within detect_po_format, not globally.
a = s.index('def detect_po_format(')
b = s.index('\n@app.get(', a)
part = s[a:b]
# Existing scores dictionary and empty-text dictionary both include walmart key.
part = part.replace('"walmart": 0,', '"walmart": 0,\n            "amazon": 0,')
needle = '    # FIND HIGHEST SCORE'
marker = '    # -----------------------------------------------------\n    # FIND HIGHEST SCORE'
addition = '''    # AMAZON: match legal entity, not generic Amazon product mentions.
    if "AMAZON RETAIL INDIA PRIVATE LIMITED" in text_upper:
        scores["amazon"] += 10
    if "PO ITEMS (" in text_upper and "SHIP WINDOW" in text_upper:
        scores["amazon"] += 3

'''
if 'scores["amazon"] += 10' not in part:
    idx = part.index(marker)
    part = part[:idx] + addition + part[idx:]
s = s[:a] + part + s[b:]
# Add to health supported formats, preserving any previous additions.
health_start = s.index('def health():')
health_end = s.index('@app.post(', health_start)
health = s[health_start:health_end]
if '"amazon"' not in health:
    health = health.replace('"walmart",', '"walmart",\n            "amazon",')
    s = s[:health_start] + health + s[health_end:]
p.write_text(s, encoding='utf-8')
print('Amazon registered in main.py')
