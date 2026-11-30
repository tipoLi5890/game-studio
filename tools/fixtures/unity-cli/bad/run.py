"""Usage:
    unity test . --mode PlayMode --output out.xml
"""
GLOBAL = ['--format', 'json', '--non-interactive']
def go(cli, project, extra):
    cmd = [cli, 'test', project, '--output', 'r.xml']
    cmd += ['--mode', 'EditMode', '--fake-py-flag'] + GLOBAL + (['--'] + extra if extra else [])
    unity = cli
    return cmd, [unity, 'command', 'editor', 'status', '--whatever']
