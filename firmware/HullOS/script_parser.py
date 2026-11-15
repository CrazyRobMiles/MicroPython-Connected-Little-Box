version = "3.0.0"

# Node type constants — single chars to minimise RAM on MicroPython
EXEC    = "x"   # [EXEC,    code_str,  line_no]
EVAL_JF = "?"   # [EVAL_JF, cond_str,  jump_target, line_no]  — jump if false
JUMP    = "j"   # [JUMP,    target]
STOP    = "."   # [STOP]


class ParseError(Exception):
    pass


def _close_block(nodes, frame):
    """
    Emit the closing code for a completed block and patch all outstanding
    forward references (break jumps, condition false-jumps, body-end jumps).

    frame layout: [block_type, start_node_idx, break_jump_indices, header_indent]
    """
    btype, bidx, breaks, _ = frame
    here = len(nodes)

    if btype == 'while':
        nodes.append([JUMP, bidx])   # loop back to condition
        after = len(nodes)
        nodes[bidx][2] = after       # patch condition false-jump → after loop
        for bi in breaks:
            nodes[bi][1] = after     # patch break jumps → after loop

    elif btype == 'if':
        nodes[bidx][2] = here        # patch condition false-jump → here (no else)

    elif btype == 'else':
        nodes[bidx][1] = here        # patch end-of-if-body jump → here
        for bi in breaks:
            nodes[bi][1] = here


def parse(source):
    """
    Parse a PythonIsh script into an executable node list in a single pass.

    Block structure is determined purely by indentation — no 'end' keyword
    is needed or recognised.  When a line's indent is at or below the indent
    of an open block's header, that block is closed before the line is
    processed.  'else:' at the same indent as its 'if:' is the only
    exception: it transitions the block rather than closing it.

    Tabs are treated as 4 spaces for indent measurement.

    Stack entries: [block_type, start_node_idx, break_jump_indices, header_indent]

    Supported keywords
    ------------------
    if <condition>:   — conditional block
    else:             — else branch (same indent as its if:)
    while <condition>: — loop; use 'while True:' for an infinite loop
    break             — exit innermost while loop
    continue          — jump to innermost while condition

    Everything else is handed verbatim to exec() / eval().

    Example
    -------
        count = 0
        while count < 4:
            move(300)
            turn(90)
            count = count + 1
    """
    nodes = []
    stack = []   # [block_type, start_node_idx, break_jump_indices, header_indent]

    for line_no, raw in enumerate(source.split('\n'), 1):
        line = raw.strip()

        if not line or line.startswith('#'):
            continue

        # Measure indent (tabs → 4 spaces)
        indent = 0
        for ch in raw:
            if ch == ' ':
                indent += 1
            elif ch == '\t':
                indent += 4
            else:
                break

        parts = line.split(None, 1)
        kw   = parts[0].lower()
        rest = parts[1].rstrip(':').strip() if len(parts) > 1 else ''

        # Close any blocks whose body has ended at this indent level.
        # 'else:' at the exact indent of its 'if:' is a transition, not a close.
        while stack:
            if indent <= stack[-1][3]:
                if kw == 'else' and stack[-1][0] == 'if' and indent == stack[-1][3]:
                    break
                _close_block(nodes, stack.pop())
            else:
                break

        # ---- keywords -------------------------------------------------------

        if kw == 'if':
            if not rest:
                raise ParseError(f"Line {line_no}: 'if' requires a condition")
            idx = len(nodes)
            nodes.append([EVAL_JF, rest, -1, line_no])
            stack.append(['if', idx, [], indent])

        elif kw == 'else':
            if not stack or stack[-1][0] != 'if' or stack[-1][3] != indent:
                raise ParseError(f"Line {line_no}: 'else' without matching 'if'")
            frame = stack[-1]
            jmp_idx = len(nodes)
            nodes.append([JUMP, -1])              # end-of-if-body jump (patched below)
            nodes[frame[1]][2] = len(nodes)       # patch if-false → start of else body
            stack[-1] = ['else', jmp_idx, frame[2], indent]

        elif kw == 'while':
            if not rest:
                raise ParseError(f"Line {line_no}: 'while' requires a condition")
            idx = len(nodes)
            nodes.append([EVAL_JF, rest, -1, line_no])
            stack.append(['while', idx, [], indent])

        elif kw == 'break':
            jmp_idx = len(nodes)
            nodes.append([JUMP, -1])
            for frame in reversed(stack):
                if frame[0] == 'while':
                    frame[2].append(jmp_idx)
                    break
            else:
                raise ParseError(f"Line {line_no}: 'break' outside loop")

        elif kw == 'continue':
            found = False
            for frame in reversed(stack):
                if frame[0] == 'while':
                    nodes.append([JUMP, frame[1]])
                    found = True
                    break
            if not found:
                raise ParseError(f"Line {line_no}: 'continue' outside loop")

        # ---- everything else goes to exec() ---------------------------------

        else:
            nodes.append([EXEC, line, line_no])

    # End of source — close any remaining open blocks
    while stack:
        _close_block(nodes, stack.pop())

    nodes.append([STOP])
    return nodes
