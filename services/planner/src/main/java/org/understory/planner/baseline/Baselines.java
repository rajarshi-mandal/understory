package org.understory.planner.baseline;

import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import org.understory.planner.domain.Task;
import org.understory.planner.domain.WorkGroup;
import org.understory.planner.schedule.RouteSchedule;

public final class Baselines {

    public static final long RANDOM_SEED = 20261026L;

    private static final Map<String, Dispatcher> DISPATCHERS = createDispatchers();

    private Baselines() {
    }

    public static Map<String, Dispatcher> dispatchers() {
        return DISPATCHERS;
    }

    public static Map<String, List<RouteSchedule>> run(List<WorkGroup> groups, List<Task> tasks) {
        var plans = new LinkedHashMap<String, List<RouteSchedule>>();
        DISPATCHERS.forEach((name, dispatcher) -> plans.put(name, dispatcher.dispatch(groups, tasks)));
        return plans;
    }

    private static Map<String, Dispatcher> createDispatchers() {
        var dispatchers = new LinkedHashMap<String, Dispatcher>();
        dispatchers.put("largest_first", new LargestValueFirst());
        dispatchers.put("nearest_first", new NearestFirst());
        dispatchers.put("random", new RandomOrder(RANDOM_SEED));
        return Collections.unmodifiableMap(dispatchers);
    }
}
