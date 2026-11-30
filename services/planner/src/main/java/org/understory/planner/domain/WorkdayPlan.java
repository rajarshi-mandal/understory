package org.understory.planner.domain;

import java.util.ArrayList;
import java.util.List;

import ai.timefold.solver.core.api.domain.solution.PlanningEntityCollectionProperty;
import ai.timefold.solver.core.api.domain.solution.PlanningScore;
import ai.timefold.solver.core.api.domain.solution.PlanningSolution;
import ai.timefold.solver.core.api.domain.valuerange.ValueRangeProvider;
import ai.timefold.solver.core.api.score.buildin.hardmediumsoftlong.HardMediumSoftLongScore;

@PlanningSolution
public class WorkdayPlan {

    @PlanningEntityCollectionProperty
    private List<WorkGroup> groups;

    @PlanningEntityCollectionProperty
    @ValueRangeProvider
    private List<Task> tasks;

    @PlanningScore
    private HardMediumSoftLongScore score;

    WorkdayPlan() {
    }

    public WorkdayPlan(List<WorkGroup> groups, List<Task> tasks) {
        this.groups = new ArrayList<>(groups);
        this.tasks = new ArrayList<>(tasks);
    }

    public List<WorkGroup> getGroups() {
        return groups;
    }

    public List<Task> getTasks() {
        return tasks;
    }

    public HardMediumSoftLongScore getScore() {
        return score;
    }
}
