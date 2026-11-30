package org.understory.planner.service;

import java.time.Duration;
import java.util.List;
import java.util.Map;

import org.understory.planner.domain.Task;
import org.understory.planner.domain.WorkGroup;
import org.understory.planner.domain.WorkdayPlan;
import org.understory.planner.graph.WalkMatrix;

public record WorkdayProblem(WalkMatrix walkMatrix, List<Option> options, GroupingSettings grouping,
        Duration timeLimit) {

    public record Option(List<WorkGroup> groups, WorkdayPlan plan, List<Task> allTasks,
            Map<Task, UnassignedReason> excluded) {
    }

    public record GroupingSettings(String source, int minSize, int maxSize) {
    }
}
