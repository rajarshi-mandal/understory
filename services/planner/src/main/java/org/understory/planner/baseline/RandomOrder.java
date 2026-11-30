package org.understory.planner.baseline;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.Random;

import org.understory.planner.domain.Task;
import org.understory.planner.domain.WorkGroup;
import org.understory.planner.schedule.RouteSchedule;

public final class RandomOrder implements Dispatcher {

    static final int DRAWS = 31;

    private final long seed;

    public RandomOrder(long seed) {
        this.seed = seed;
    }

    @Override
    public List<RouteSchedule> dispatch(List<WorkGroup> groups, List<Task> tasks) {
        var random = new Random(seed);
        var plans = new ArrayList<List<RouteSchedule>>(DRAWS);
        for (int draw = 0; draw < DRAWS; draw++) {
            var order = new ArrayList<>(tasks);
            Collections.shuffle(order, random);
            plans.add(PartialRoute.appendInOrder(groups, order));
        }
        plans.sort(Comparator.comparingLong(RandomOrder::valueCm2));
        return plans.get(DRAWS / 2);
    }

    private static long valueCm2(List<RouteSchedule> plan) {
        return plan.stream().mapToLong(RouteSchedule::valueCm2).sum();
    }
}
