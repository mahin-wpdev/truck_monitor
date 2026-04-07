# Rebuild admin.html from backup, fixing structure issues and adding missing elements.

def main():
    with open(r'C:\Users\mahin\truck_monitor\templates\admin.html.before_external', 'r', encoding='utf-8') as f:
        lines = f.readlines()

    # We'll process line by line.
    # Issues to fix:
    # 1. Remove the stray duplicate hardware controls after system section (lines around 346-376)
    # 2. Fix logs/analytics nesting: analytics section is inside logs. We need to move it out.
    # 3. Add stat-uptime element to stats grid.

    # Let's find indices.
    logs_idx = analytics_idx = system_end_idx = stray_start_idx = None
    stats_grid_end_idx = None

    logs_idx = analytics_idx = system_start_idx = system_end_idx = stray_start_idx = None
    for i, line in enumerate(lines):
        if '<!-- Logs Section -->' in line:
            logs_idx = i
        elif logs_idx is not None and analytics_idx is None and '<!-- Analytics Section -->' in line:
            analytics_idx = i
        elif '<!-- System Configuration Section' in line:
            system_start_idx = i
        elif system_start_idx is not None and system_end_idx is None and '</section>' in line and i > system_start_idx:
            # Check if it's the closing of system (the one after its card)
            # After system card, there is a </div> then </section>. Find that.
            # Actually look for a pattern: after system_start_idx, we want the first </section> that appears after a large block.
            system_end_idx = i
        elif system_end_idx is not None and stray_start_idx is None and '<div class="flex"' in line and i > system_end_idx:
            stray_start_idx = i
        # Find stats-grid opening and its closing to add uptime
        if 'id="stats-grid"' in line:
            # find the closing of this div (the stats grid)
            # It opens with <div class="stats" id="stats-grid"> and then contains multiple stat divs, then closes with </div>.
            # We'll find the matching closing tag.
            depth = 0
            for j in range(i, len(lines)):
                if '<div' in lines[j] and 'class="stats"' in lines[j]:
                    depth += 1
                if '</div>' in lines[j]:
                    depth -= 1
                    if depth == 0:
                        stats_grid_end_idx = j
                        break

    print(f"Indices: logs={logs_idx}, analytics={analytics_idx}, system_start={system_start_idx}, system_end={system_end_idx}, stray_start={stray_start_idx}, stats_grid_end={stats_grid_end_idx}")

    # Validate we found everything
    if None in (logs_idx, analytics_idx, system_start_idx, system_end_idx, stray_start_idx, stats_grid_end_idx):
        print("ERROR: Could not find all required sections")
        return

    # Build new lines list
    new_lines = []

    # Part 1: Everything up to and including the stats-grid closing tag, but we will insert stat-uptime before closing stats grid.
    # We'll copy lines up to stats_grid_end_idx, then insert the uptime stat before the closing </div>.
    # Find the exact line of the closing </div> for stats-grid. That's stats_grid_end_idx.
    # Insert before that line.
    # However, we want to keep the stats-grid content as is and add a new stat div before the closing of stats-grid.
    # The stats-grid is a container that holds multiple .stat divs. The closing </div> at stats_grid_end_idx is the one that closes the stats-grid container.
    # So we'll add new stat block just before that line.

    # Let's construct:
    # Copy from start to stats_grid_end_idx (exclusive) then add new stat, then copy the closing line, then continue.

    # But careful: the stats section code:
    #   <div class="stats" id="stats-grid">
    #   <div class="stat">...</div>
    #   ...
    #   </div> <- this is the line at stats_grid_end_idx
    # So we want to insert new stat before that closing line.

    # First, copy lines up to stats_grid_end_idx (excluding that line)
    new_lines = lines[:stats_grid_end_idx]

    # Insert new stat for uptime
    new_lines.append('	<div class="stat">\n')
    new_lines.append('	<div class="stat-label">সার্ভার একটিভ</div>\n')
    new_lines.append('	<div class="stat-value" id="stat-uptime">-</div>\n')
    new_lines.append('	</div>\n')

    # Append the closing </div> of stats-grid
    new_lines.append(lines[stats_grid_end_idx])
    new_lines.append('\n')

    # After stats section, there is a button "Refresh". That line is at stats_grid_end_idx+1? Let's check: after stats-grid closing, there is a button line: <button class="btn btn-blue" onclick="loadStats()">📊 রিফ্রেশ</button>
    # We'll continue from stats_grid_end_idx+1.

    # Now we need to continue copying until we reach logs section (or system section) while also fixing logs/analytics.

    # We'll set a pointer to resume copying after stats.
    resume_idx = stats_grid_end_idx + 1
    # But we need to handle logs and analytics. We'll process that area specially.

    # First, copy from resume_idx up to logs_idx (the <!-- Logs Section --> line)
    new_lines.extend(lines[resume_idx:logs_idx])

    # Now handle logs section: we want to produce logs section (with its card) then close it, then analytics section.
    # The logs section starts with: <!-- Logs Section --> <section id="logs" ...> <div class="card"> header... </div> (no close for card?) Actually the header is: <div class="flex...">...</div> then blank then analytics.
    # We'll reconstruct logs section:
    # Lines in original:
    # logs_idx: comment
    # logs_idx+1: <section id="logs"...>
    # logs_idx+2: <div class="card">
    # logs_idx+3: <div class="flex..."> header lines
    # ... up to a closing </div> (the header's close). Which line is that? It's the line after the button. Let's find it:
    # In the backup, after the button line (line 211) there is a </div> (line 212). That closes the flex div. Then line 213 is blank. Then analytics starts.
    # So the card is not closed; it's left open for analytics to be inside (incorrectly). So we need to close the card after that header close.
    # So:
    #   add comment
    #   add section open
    #   add card div open
    #   add flex header lines up to and including the header </div>
    #   then add closing card: </div>
    #   then close section: </section>
    #   then add logs-list container

    # Add Logs Section comment
    new_lines.append(lines[logs_idx])  # <!-- Logs Section -->
    new_lines.append(lines[logs_idx+1])  # <section id="logs"...>
    new_lines.append(lines[logs_idx+2])  # <div class="card">
    new_lines.append(lines[logs_idx+3])  # <div class="flex...">

    # Find the line of the closing </div> for the header within the logs card. That's the next occurrence of '</div>' after the button line.
    header_close_idx = None
    for i in range(logs_idx+3, analytics_idx):
        if lines[i].strip() == '</div>':
            header_close_idx = i
            break
    if header_close_idx is None:
        print("ERROR: Could not find logs header close")
        return

    # Add lines from logs_idx+4 up to header_close_idx inclusive.
    for i in range(logs_idx+4, header_close_idx+1):
        new_lines.append(lines[i])

    # Close the card and section
    new_lines.append('\t</div>\n')  # close .card
    new_lines.append('</section>\n')
    new_lines.append('<div class="logs-container" id="logs-list">\n')
    new_lines.append('লোড হচ্ছে...\n')
    new_lines.append('</div>\n')

    # Now Analytics Section: we need to include the analytics section from its comment to before the stray or before system?
    # The analytics section goes from analytics_idx to system_start_idx? Actually in backup, analytics ends before the stray block? The analytics section ends with </section> at line 249, which is before system section (line 257). So we can copy from analytics_idx to system_start_idx (since analytics section ends before system_start_idx). But we need to include everything from the comment to the closing </section> inclusive.
    # Determine analytics end: find the next '</section>' after analytics_idx and before system_start_idx.
    analytics_end_idx = None
    for i in range(analytics_idx, system_start_idx):
        if '</section>' in lines[i]:
            analytics_end_idx = i
            break
    if analytics_end_idx is None:
        analytics_end_idx = system_start_idx - 1

    # Add analytics section including all its lines
    new_lines.extend(lines[analytics_idx:analytics_end_idx+1])
    new_lines.append('\n')

    # Now System Configuration section: we need to copy from system_start_idx to system_end_idx inclusive, but we must exclude the stray duplicate controls that come after system_end_idx. The system_end_idx is the closing </section> of system. After that, there is the stray block starting at stray_start_idx. We'll skip everything between system_end_idx+1 and stray_start_idx, then skip the stray block, and then resume at the config comment (<!-- Config Section -->) to end of file.

    # Copy system section from system_start_idx to system_end_idx+1 (including the line at system_end_idx)
    new_lines.extend(lines[system_start_idx:system_end_idx+1])
    new_lines.append('\n')

    # Now find the config comment line (<!-- Config Section -->). That's after stray block.
    config_comment_idx = None
    for i in range(stray_start_idx, len(lines)):
        if '<!-- Config Section -->' in lines[i]:
            config_comment_idx = i
            break
    if config_comment_idx is None:
        # Maybe stray block not as expected? Use fallback: find </main> after stray.
        config_comment_idx = stray_start_idx
        # but we'll try to find closing main
        for i in range(stray_start_idx, len(lines)):
            if '</main>' in lines[i]:
                config_comment_idx = i
                break

    # Copy from config_comment_idx to end
    new_lines.extend(lines[config_comment_idx:])

    # Also we need to add the missing stat-uptime element. We already added it earlier in the stats grid.

    # Write result
    with open(r'C:\Users\mahin\truck_monitor\templates\admin.html', 'w', encoding='utf-8') as f:
        f.writelines(new_lines)

    print("admin.html rebuilt successfully.")

if __name__ == '__main__':
    main()
