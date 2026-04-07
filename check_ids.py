import re

# Extract all IDs from admin.html
with open(r'C:\Users\mahin\truck_monitor\templates\admin.html', 'r', encoding='utf-8') as f:
    html = f.read()

html_ids = set(re.findall(r'id="([^"]+)"', html))

# Extract IDs referenced in admin.js
with open(r'C:\Users\mahin\truck_monitor\static\admin.js', 'r', encoding='utf-8') as f:
    js = f.read()

# Find $('#id') or $("#id")
js_ids = set(re.findall(r'\$\s*\(\s*[\'"]([^\'"]+)[\'"]', js))
# Find document.getElementById('id')
js_ids.update(re.findall(r'getElementById\s*\(\s*[\'"]([^\'"]+)[\'"]', js))

print("=== IDs in HTML but NOT in JS ===")
for i in sorted(html_ids - js_ids):
    print(i)

print("\n=== IDs in JS but NOT in HTML ===")
for i in sorted(js_ids - html_ids):
    print(i)
