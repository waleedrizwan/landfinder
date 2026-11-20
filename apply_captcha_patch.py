#!/usr/bin/env python3
import re

with open('landfinder.py', 'r') as f:
    content = f.read()

# 1. Add CAPTCHA_PATTERNS after BLOCK_TITLES
# Find BLOCK_TITLES line
block_titles_match = re.search(r'BLOCK_TITLES = \(.*?\)', content, re.DOTALL)
if block_titles_match:
    # Get the full BLOCK_TITLES definition
    start = block_titles_match.start()
    # Find the end of the tuple
    lines = content[start:].split('\n')
    tuple_lines = []
    for i, line in enumerate(lines):
        tuple_lines.append(line)
        if line.strip().endswith(')'):
            break
    
    tuple_str = '\n'.join(tuple_lines)
    # Add CAPTCHA_PATTERNS before it
    new_tuple_str = '    CAPTCHA_PATTERNS = ("captcha", "recaptcha", "hcaptcha", "turnstile", "verify you are human")\n' + tuple_str
    
    # Replace in content
    content = content[:start] + new_tuple_str + content[start + len(tuple_str):]

# 2. Add captcha_solver to __init__
init_match = re.search(r'def __init__\(self, headless=False, delay=2\.5, slot=None, block=True\):(.*?)self\.slot = slot', content, re.DOTALL)
if init_match:
    # Insert after self.slot assignment
    after_slot = init_match.end()
    # Find newline after self.slot = slot
    newline_pos = content.find('\n', after_slot)
    if newline_pos != -1:
        content = content[:newline_pos + 1] + '        self.captcha_solver = None\n' + content[newline_pos + 1:]

# 3. Add _init_captcha_solver method
# Find a good place after _watch_network method
watch_network_match = re.search(r'def _watch_network\(self\):(.*?)def _minimize\(self\):', content, re.DOTALL)
if watch_network_match:
    # Insert method before _minimize
    minimize_start = content.find('def _minimize(self):')
    new_method = '''
    def _init_captcha_solver(self):
        """Lazy initialization of captcha solver."""
        if self.captcha_solver is None:
            try:
                from captcha_solver import get_solver
                self.captcha_solver = get_solver()
                return self.captcha_solver.is_available()
            except ImportError:
                log("  captcha_solver module not found")
                return False
        return self.captcha_solver.is_available()
'''
    content = content[:minimize_start] + new_method + content[minimize_start:]

# 4. Modify get method to handle captchas
# Find the BLOCK_TITLES check in get method
get_match = re.search(r'if any\(b in title for b in self\.BLOCK_TITLES\):(.*?)wait = 20', content, re.DOTALL)
if get_match:
    block_check = get_match.group(1)
    # Replace the wait logic with captcha solving
    new_block_logic = '''
                    # Check if it's a captcha page
                    is_captcha = any(p in title for p in self.CAPTCHA_PATTERNS) or \\
                                 "data-sitekey" in self.page.content().lower() or \\
                                 "g-recaptcha" in self.page.content().lower()
                    
                    if is_captcha and self._init_captcha_solver():
                        log("  captcha detected, attempting to solve...")
                        if self.captcha_solver.detect_and_solve(self.page, url):
                            log("  captcha solved, continuing...")
                            # Reload page after solving
                            self.page.goto(url, wait_until="domcontentloaded", timeout=60000)
                            # Check title again
                            title = (self.page.title() or "").lower()
                            if not any(b in title for b in self.BLOCK_TITLES):
                                # Captcha solved successfully, continue with page read
                                html = self.page.content()
                                self._show_label()
                                lap("read")
                                time.sleep(self.delay + random.random() * self.delay)
                                lap("delay")
                                break
                    
                    wait = 10'''
    
    # Replace the original block
    content = content.replace(get_match.group(0), 'if any(b in title for b in self.BLOCK_TITLES):' + new_block_logic)

# 5. Add captcha solver import at the end of the file
content += '''
# Always include captcha solver in case sites start using it
try:
    from captcha_solver import get_solver
    log("Captcha solver: %s" % ("ready" if get_solver().is_available() else "disabled (set TWO_CAPTCHA_API_KEY)"))
except ImportError:
    pass
'''

# Write updated file
with open('landfinder_modified.py', 'w') as f:
    f.write(content)

print('Created landfinder_modified.py with captcha solving')
