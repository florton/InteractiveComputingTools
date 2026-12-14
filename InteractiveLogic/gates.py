def And(first, second=False, *args):
    return all((first,second)+args)

def Or(first, second=False, *args):
    return any((first,second)+args)

def Nor(first, second=False, *args):
    return not Or(first, second, *args)

def Nand(first, second=False, *args):
    return not And(first, second, *args)

# With 3+ inputs this is "exactly one input on" (Logisim's default),
# not odd parity.
def Xor(first, second=False, *args):
    inputs = list(args)+[first]+[second]
    return(inputs.count(True) == 1)

def Xnor(first, second=False, *args):
    return not Xor(first, second, *args)

GATE_FUNCTIONS = {
    'NOT': Nor,
    'AND': And,
    'OR': Or,
    'NOR': Nor,
    'NAND': Nand,
    'XOR': Xor,
    'XNOR': Xnor,
}

def Sources(component):
    # A line reads the component at its start; everything else reads the
    # lines connected to its inputs
    if component[2] == 'LINE':
        return [component[0][1]]
    return component[3]

def Apply(name, inputs):
    # Turn the values feeding a component into its output value
    inputs = [bool(value) for value in inputs] or [False]
    if name in ('LINE', 'LIGHT'):
        return any(inputs)
    return GATE_FUNCTIONS[name](*inputs)

# One simulation step: a component's new value from its sources' current values.
# Used by the live simulation, which takes one step per gate (unit delay),
# so feedback circuits such as latches and flip-flops work.
def Evaluate(component):
    if not component:
        return False
    if component[2] in ('SWITCH', 'CLOCK'):
        return component[4]
    return Apply(component[2], [bool(source and source[4]) for source in Sources(component)])

class LoopError(Exception):
    pass

# Settle a component from the switches alone (used for truth tables).
# Raises LoopError if a feedback loop feeds it, since its value would then
# depend on history and not just on the switches.
def Settle(component, memo, onPath):
    if not component:
        return False
    if component[2] in ('SWITCH', 'CLOCK'):
        return component[4]
    key = id(component)
    if key in memo:
        return memo[key]
    if key in onPath:
        raise LoopError()
    onPath.add(key)
    values = [Settle(source, memo, onPath) for source in Sources(component)]
    onPath.discard(key)
    memo[key] = Apply(component[2], values)
    return memo[key]

# Returns the settled value of `component`, or None if a feedback loop feeds it
def BuildTree(component, loadedLines=None):
    try:
        return Settle(component, {}, set())
    except LoopError:
        return None
