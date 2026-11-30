package org.understory.planner.baseline;

import java.util.List;

import org.understory.planner.domain.Task;
import org.understory.planner.domain.WorkGroup;
import org.understory.planner.schedule.RouteSchedule;

public interface Dispatcher {

    List<RouteSchedule> dispatch(List<WorkGroup> groups, List<Task> tasks);
}
