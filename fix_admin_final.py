# Fix admin.html to make it fully functional.

input_path = r'C:\Users\mahin\truck_monitor\templates\admin.html.before_external'
output_path = r'C:\Users\mahin\truck_monitor\templates\admin.html'

with open(input_path, 'r', encoding='utf-8') as f:
    lines = f.readlines()

# 1. Find stats-grid container and add stat-uptime before closing </div>
stats_grid_idx = None
for i, line in enumerate(lines):
    if 'id="stats-grid"' in line:
        # Find matching closing </div> of stats grid
        depth = 0
        for j in range(i, len(lines)):
            if '<div' in lines[j] and 'class="stats"' in lines[j]:
                depth += 1
            if '</div>' in lines[j]:
                depth -= 1
                if depth == 0:
                    stats_grid_idx = j
                    break
        break

if stats_grid_idx is None:
    print("WARNING: Could not find stats-grid closing tag")
else:
    # Insert uptime stat before closing tag
    indent = '\t'  # stats children are indented with tab
    new_stat = [
        indent + '<div class="stat">\n',
        indent + '<div class="stat-label">সার্ভার একটিভ</div>\n',
        indent + '<div class="stat-value" id="stat-uptime">-</div>\n',
        indent + '</div>\n'
    ]
    lines = lines[:stats_grid_idx] + new_stat + lines[stats_grid_idx:]
    # Adjust subsequent indices by +4 lines added
    offset = 4
    # We'll need to adjust other indices later, but we'll recalc fresh after this insertion.

# Re-read lines to recompute indices after insertion
# Instead of adjusting manually, we'll do operations after this insertion by re-finding key markers.
# Let's continue using modified lines.

# 2. Find logs section and analytics section, restructure.
# Find logs start, analytics start, system start, etc.
logs_idx = analytics_idx = system_start_idx = system_end_idx = stray_start_idx = None

for i, line in enumerate(lines):
    if '<!-- Logs Section -->' in line:
        logs_idx = i
    elif logs_idx is not None and analytics_idx is None and '<!-- Analytics Section -->' in line:
        analytics_idx = i
    elif '<!-- System Configuration Section' in line:
        system_start_idx = i
    elif system_start_idx is not None and system_end_idx is None and '</section>' in line and i > system_start_idx:
        # This is likely the system end; check that it is after the card close.
        system_end_idx = i
    elif system_end_idx is not None and stray_start_idx is None and '<div class="flex"' in line and i > system_end_idx:
        stray_start_idx = i

print(f"After insert: logs={logs_idx}, analytics={analytics_idx}, system_start={system_start_idx}, system_end={system_end_idx}, stray_start={stray_start_idx}")

if None in (logs_idx, analytics_idx, system_start_idx, system_end_idx, stray_start_idx):
    print("ERROR: Missing indices after stats insertion")
    exit(1)

# 3. Build new content: up to logs section, then fixed logs, then analytics, then system, then after stray (config comment onward)

new_lines = []

# Copy everything before logs section
new_lines.extend(lines[:logs_idx])

# Build fixed logs section:
# Get lines from logs_idx up to the header closing </div> inside logs card.
# Structure:
# logs_idx: comment
# logs_idx+1: <section id="logs"...>
# logs_idx+2: <div class="card">
# logs_idx+3: <div class="flex..."> header start
# Need to find the closing </div> for that header.
header_close_idx = None
for i in range(logs_idx+3, analytics_idx):
    if lines[i].strip() == '</div>':
        header_close_idx = i
        break
if header_close_idx is None:
    print("ERROR: Could not find logs header closing")
    exit(1)

# Add logs section lines up to header_close_idx
for i in range(logs_idx, header_close_idx+1):
    new_lines.append(lines[i])

# Close the card and section, then add logs-list container
new_lines.append('\t</div>\n')  # close .card
new_lines.append('</section>\n')
new_lines.append('<div class="logs-container" id="logs-list">\n')
new_lines.append('লোড হচ্ছে...\n')
new_lines.append('</div>\n')

# Now add analytics section: from analytics_idx to before system_start_idx
# Find the end of analytics section (closing </section>)
analytics_end_idx = None
for i in range(analytics_idx, system_start_idx):
    if '</section>' in lines[i]:
        analytics_end_idx = i
        break
if analytics_end_idx is None:
    analytics_end_idx = system_start_idx - 1

# Add analytics section including its lines
new_lines.extend(lines[analytics_idx:analytics_end_idx+1])
new_lines.append('\n')

# Add system configuration section: from system_start_idx to system_end_idx inclusive
new_lines.extend(lines[system_start_idx:system_end_idx+1])
new_lines.append('\n')

# Now skip stray block and resume from config comment or closing main.
# Find the config comment after stray_start_idx
config_comment_idx = None
for i in range(stray_start_idx, len(lines)):
    if '<!-- Config Section -->' in lines[i]:
        config_comment_idx = i
        break
if config_comment_idx is None:
    # fallback: find the next occurrence of '</main>'
    for i in range(stray_start_idx, len(lines)):
        if '</main>' in lines[i]:
            config_comment_idx = i + 1
            break
if config_comment_idx is None:
    config_comment_idx = stray_start_idx  # risky

# Copy from config_comment_idx to end
new_lines.extend(lines[config_comment_idx:])

# Write output
with open(output_path, 'w', encoding='utf-8') as f:
    f.writelines(new_lines)

print("Admin HTML fixed successfully!")
