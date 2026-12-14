"""Gate logic and truth tables. No pygame here: truth tables are worked out in
other processes, which only need to import this module.

Values are True (1), False (0) or None, which means unknown (X): a short
circuit, or a gate whose inputs aren't settled yet.
"""

X = None

# ---------- three-valued gates ----------

def And(inputs):
    if False in inputs:
        return False
    if X in inputs:
        return X
    return True

def Or(inputs):
    if True in inputs:
        return True
    if X in inputs:
        return X
    return False

def Not(value):
    return X if value is X else not value

# With 3+ inputs this means "exactly one input on" (Logisim's default),
# not odd parity
def Xor(inputs):
    if X in inputs:
        return X
    return inputs.count(True) == 1

GATES = {
    'AND':  And,
    'OR':   Or,
    'NOT':  lambda inputs: Not(inputs[0]),
    'NAND': lambda inputs: Not(And(inputs)),
    'NOR':  lambda inputs: Not(Or(inputs)),
    'XOR':  Xor,
    'XNOR': lambda inputs: Not(Xor(inputs)),
}

def GateOutput(kind, inputs):
    return GATES[kind](inputs)

def Resolve(values):
    """The value on an input pin, given the values of every wire into it.
    No wire reads as 0 (as if the pin were pulled low). Wires that agree
    give their value; wires that disagree are a short circuit: X."""
    if not values:
        return False
    first = values[0]
    for value in values[1:]:
        if value != first:
            return X
    return first

def IsConflict(values):
    return len(values) > 1 and Resolve(values) is X and X not in values

def Text(value):
    return 'X' if value is X else str(int(value))

# ---------- truth tables ----------
# They work on a "netlist": plain data describing the circuit, which can be
# sent to other processes.
#   {'parts':    [(kind, [[source index, ...] per input pin]), ...],
#    'switches': [part index, ...],
#    'lights':   [part index, ...]}

def FindLoop(netlist):
    """True if a feedback loop feeds any light. Such a light depends on
    history, not just the switches, so it has no truth table."""
    parts = netlist['parts']
    DONE, ON_PATH = 1, 2
    state = {}
    for light in netlist['lights']:
        if light in state:
            continue
        # iterative depth-first search: (part, iterator over its sources)
        stack = [(light, iter(Sources(parts, light)))]
        state[light] = ON_PATH
        while stack:
            part, sources = stack[-1]
            source = next(sources, None)
            if source is None:
                state[part] = DONE
                stack.pop()
            elif state.get(source) == ON_PATH:
                return True
            elif source not in state:
                state[source] = ON_PATH
                stack.append((source, iter(Sources(parts, source))))
    return False

def Sources(parts, index):
    return [source for pin in parts[index][1] for source in pin]

def Settle(netlist, switchValues):
    """Light values for one setting of the switches (no loops allowed)."""
    parts = netlist['parts']
    values = dict(zip(netlist['switches'], switchValues))

    def Value(index):
        if index in values:
            return values[index]
        kind, pins = parts[index]
        inputs = [Resolve([Value(source) for source in pin]) for pin in pins]
        if kind == 'LIGHT':
            result = inputs[0]
        elif kind in GATES:
            result = GateOutput(kind, inputs)
        else:
            # a clock: truth tables don't allow them
            result = X
        values[index] = result
        return result

    return [Value(light) for light in netlist['lights']]

def SwitchValues(row, count):
    """Row number -> switch values, first switch as the most significant bit."""
    return [bool(row >> (count - 1 - bit) & 1) for bit in range(count)]

def TruthRows(netlist, start, stop):
    """Light values for truth table rows start..stop-1."""
    count = len(netlist['switches'])
    return [Settle(netlist, SwitchValues(row, count)) for row in range(start, stop)]
