# Fix admin.html structure
with open('templates/admin.html', 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Find key indices
logs_idx = analytics_idx = system_idx = system_end_idx = orphan_idx = config_idx = header_closer_idx = None

for i, line in enumerate(lines):
    if '<!-- Logs Section -->' in line:
        logs_idx = i
    if '<!-- Analytics Section -->' in line and logs_idx is not None:
        analytics_idx = i
    if '<!-- System Configuration Section' in line:
        system_idx = i
    if system_idx is not None and system_end_idx is None and '</section>' in line and i > system_idx:
        if i > 0 and '</div>' in lines[i-1]:
            system_end_idx = i
    if system_end_idx is not None and orphan_idx is None and '<div class="flex"' in line and i > system_end_idx:
        orphan_idx = i
    if '<!-- Config Section -->' in line:
        config_idx = i

# Find header closer within logs before analytics
for i in range(logs_idx, analytics_idx):
    if lines[i].strip() == '</div>':
        j = i+1
        while j < len(lines) and lines[j].strip() == '':
            j += 1
        if j < len(lines) and '<!-- Analytics Section -->' in lines[j]:
            header_closer_idx = i
            break

if None in (logs_idx, analytics_idx, system_idx, system_end_idx, orphan_idx, config_idx, header_closer_idx):
    print("ERROR: Could not find sections:", logs_idx, analytics_idx, system_idx, system_end_idx, orphan_idx, config_idx, header_closer_idx)
    exit(1)

# Build new content
new_lines = []

# Part A: Everything before logs section
new_lines.extend(lines[:logs_idx])

# Part B: Logs section start up to header closer
new_lines.append(lines[logs_idx])  # comment
new_lines.append(lines[logs_idx+1])  # <section id="logs"...>
new_lines.append(lines[logs_idx+2])  # <div class="card">
new_lines.append(lines[logs_idx+3])  # <div class="flex...">
for i in range(logs_idx+4, header_closer_idx+1):
    new_lines.append(lines[i])

# Close card and section, add logs-list
new_lines.append('\t</div>\n')  # close .card
new_lines.append('</section>\n')
new_lines.append('<div class="logs-container" id="logs-list">\n')
new_lines.append('লোড হচ্ছে...\n')
new_lines.append('</div>\n')

# Part C: Analytics section
# Find analytics end (the closing </section> before system)
analytics_end_idx = None
for i in range(analytics_idx, system_idx):
    if '</section>' in lines[i]:
        analytics_end_idx = i
        break
if analytics_end_idx is None:
    analytics_end_idx = system_idx - 1
new_lines.extend(lines[analytics_idx:analytics_end_idx+1])
new_lines.append('\n')

# Part D: System section
new_lines.extend(lines[system_idx:system_end_idx+1])
new_lines.append('\n')

# Part E: After orphan: from config_idx to end
new_lines.extend(lines[config_idx:])

# Write back
with open('templates/admin.html', 'w', encoding='utf-8') as f:
    f.writelines(new_lines)

print("admin.html structure fixed!")
