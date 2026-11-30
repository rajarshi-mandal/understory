package org.understory.planner.schedule;

import java.util.Comparator;
import java.util.List;

public record PlanScore(boolean feasible, long valueCm2, long penalty) implements Comparable<PlanScore> {

    private static final Comparator<PlanScore> ORDER = Comparator.comparing(PlanScore::feasible)
            .thenComparingLong(PlanScore::valueCm2)
            .thenComparing(Comparator.comparingLong(PlanScore::penalty).reversed());

    public static PlanScore of(List<RouteSchedule> routes) {
        return of(DaySchedule.of(routes));
    }

    public static PlanScore of(DaySchedule day) {
        return new PlanScore(day.isFeasible(), day.valueCm2(), day.softPenalty());
    }

    @Override
    public int compareTo(PlanScore other) {
        return ORDER.compare(this, other);
    }
}
