"""Request-local node durations, not live progress or provider billing."""
from time import perf_counter


def timed_node(name, function):
    def run(state):
        started = perf_counter()
        update = function(state)  # Propagate errors/interrupts; never retry inference.
        return {**update, 'stage_timings': [*state.get('stage_timings',[]),
            {'stage':name,'iteration':state.get('iteration',0),
             'elapsed_ms':round(max(0.,perf_counter()-started)*1000,3)}]}
    return run
