package org.understory.planner.baseline;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Optional;

import org.understory.planner.domain.Task;
import org.understory.planner.domain.WorkGroup;
import org.understory.planner.schedule.RouteSchedule;

public final class NearestFirst implements Dispatcher {

    @Override
    public List<RouteSchedule> dispatch(List<WorkGroup> groups, List<Task> tasks) {
        List<PartialRoute> routes = PartialRoute.forGroups(groups);
        var remaining = new ArrayList<>(tasks);
        var active = new ArrayList<>(routes);
        while (!active.isEmpty()) {
            PartialRoute route = active.stream().min(Comparator.comparingLong(PartialRoute::clock)).orElseThrow();
            Optional<Task> nearest = remaining.stream()
                    .filter(task -> route.startIfAppended(task).isPresent())
                    .min(Comparator.comparingLong(route::walkSecondsTo)
                            .thenComparing(Comparator.comparingDouble(Task::getValueM2).reversed())
                            .thenComparing(Task::getPatchId));
            if (nearest.isPresent()) {
                route.append(nearest.get());
                remaining.remove(nearest.get());
            } else {
                active.remove(route);
            }
        }
        return PartialRoute.schedules(routes);
    }
}
