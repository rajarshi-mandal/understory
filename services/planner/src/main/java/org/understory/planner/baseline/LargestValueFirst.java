package org.understory.planner.baseline;

import java.util.Comparator;
import java.util.List;

import org.understory.planner.domain.Task;
import org.understory.planner.domain.WorkGroup;
import org.understory.planner.schedule.RouteSchedule;

public final class LargestValueFirst implements Dispatcher {

    @Override
    public List<RouteSchedule> dispatch(List<WorkGroup> groups, List<Task> tasks) {
        List<Task> order = tasks.stream()
                .sorted(Comparator.comparingDouble(Task::getValueM2).reversed().thenComparing(Task::getPatchId))
                .toList();
        return PartialRoute.appendInOrder(groups, order);
    }
}
