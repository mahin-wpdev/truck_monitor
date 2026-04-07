# Fix admin.html structure: separate logs/analytics, remove stray duplicate hardware block.
path = r'C:\Users\mahin\truck_monitor\templates\admin.html'
with open(path, 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Find key indices
logs_idx = analytics_idx = system_start_idx = system_end_idx = stray_start_idx = config_idx = None

for i, line in enumerate(lines):
    if '<!-- Logs Section -->' in line:
        logs_idx = i
    elif logs_idx is not None and analytics_idx is None and '<!-- Analytics Section -->' in line:
        analytics_idx = i
    elif '<!-- System Configuration Section' in line:
        system_start_idx = i
    elif system_start_idx is not None and system_end_idx is None and '</section>' in line and i > system_start_idx:
        # Likely the system closing; but there might be other </section> inside? The system section has only one card and then closing.
        system_end_idx = i
    elif system_end_idx is not None and stray_start_idx is None and '<div class="flex"' in line and i > system_end_idx:
        stray_start_idx = i
    elif '<!-- Config Section -->' in line:
        config_idx = i

print(f"Indices: logs={logs_idx}, analytics={analytics_idx}, system_start={system_start_idx}, system_end={system_end_idx}, stray_start={stray_start_idx}, config={config_idx}")

if None in (logs_idx, analytics_idx, system_start_idx, system_end_idx, stray_start_idx, config_idx):
    print("ERROR: missing indices")
    exit(1)

# Build new lines

new_lines = []

# 1. Up to logs_idx (not including logs comment)
new_lines.extend(lines[:logs_idx])

# 2. Logs section: from logs_idx to header close within logs.
# We need: comment, section open, card open, header lines up to the closing </div> of the header, then close card and section, then logs-list container.
# Add logs comment
new_lines.append(lines[logs_idx])
new_lines.append(lines[logs_idx+1])  # <section id="logs"...>
new_lines.append(lines[logs_idx+2])  # <div class="card">
new_lines.append(lines[logs_idx+3])  # <div class="flex..."> header start

# Find the closing </div> of that header before analytics
header_close_idx = None
for i in range(logs_idx+4, analytics_idx):
    if lines[i].strip() == '</div>':
        header_close_idx = i
        break
if header_close_idx is None:
    print("ERROR: header close not found")
    exit(1)

# Include lines up to header_close_idx
for i in range(logs_idx+4, header_close_idx+1):
    new_lines.append(lines[i])

# Close card and section, add logs-container
new_lines.append('\t</div>\n')  # close .card
new_lines.append('</section>\n')
new_lines.append('<div class="logs-container" id="logs-list">\n')
new_lines.append('লোড হচ্ছে...\n')
new_lines.append('</div>\n')

# 3. Analytics section: from analytics_idx to system_start_idx (or to the end of its own section)
# Find analytics section end (closing </section>)
analytics_end_idx = None
for i in range(analytics_idx, system_start_idx):
    if '</section>' in lines[i]:
        analytics_end_idx = i
        break
if analytics_end_idx is None:
    analytics_end_idx = system_start_idx - 1

# Add analytics section lines
new_lines.extend(lines[analytics_idx:analytics_end_idx+1])
new_lines.append('\n')

# 4. System section: from system_start_idx to system_end_idx inclusive
new_lines.extend(lines[system_start_idx:system_end_idx+1])
new_lines.append('\n')

# 5. After stray block: from config_idx to end
new_lines.extend(lines[config_idx:])

# Write
with open(path, 'w', encoding='utf-8') as f:
    f.writelines(new_lines)

print("Structure fixed successfully")
