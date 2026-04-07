# Add server uptime stat to admin.html
path = r'C:\Users\mahin\truck_monitor\templates\admin.html'
with open(path, 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Find line with id="stat-hardware"
hardware_line_idx = None
for i, line in enumerate(lines):
    if 'id="stat-hardware"' in line:
        hardware_line_idx = i
        break

if hardware_line_idx is None:
    print("ERROR: Could not find stat-hardware")
    exit(1)

# After that line, there should be a closing </div> on a subsequent line.
# Find the next line that contains only whitespace and </div> (the closing of the hardware stat)
close_idx = None
for i in range(hardware_line_idx+1, len(lines)):
    if lines[i].strip() == '</div>':
        close_idx = i
        break

if close_idx is None:
    print("ERROR: Could not find closing </div> after hardware stat")
    exit(1)

# Insert new stat block after close_idx
new_stat = [
    '\t<div class="stat">\n',
    '\t<div class="stat-label">সার্ভার একটিভ</div>\n',
    '\t<div class="stat-value" id="stat-uptime">-</div>\n',
    '\t</div>\n'
]

# Insert new lines after close_idx
new_lines = lines[:close_idx+1] + new_stat + lines[close_idx+1:]

with open(path, 'w', encoding='utf-8') as f:
    f.writelines(new_lines)

print("stat-uptime added successfully")
