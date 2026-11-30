package org.understory.planner.solver;

import java.time.Duration;
import java.time.temporal.ChronoUnit;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import ai.timefold.solver.core.api.score.buildin.hardmediumsoftlong.HardMediumSoftLongScore;
import ai.timefold.solver.core.config.solver.termination.TerminationConfig;

import org.understory.planner.baseline.ValuePerMinute;
import org.understory.planner.domain.WorkdayPlan;
import org.understory.planner.schedule.PlanScore;
import org.understory.planner.schedule.RouteSchedule;

public final class WarmStartSearch {

    public static final String VALUE_PER_MINUTE = "value_per_minute";

    private static final Duration MIN_SOLVE_TIME = Duration.ofMillis(10);

    public record Outcome(List<RouteSchedule> routes, HardMediumSoftLongScore score, String warmStart,
            String fallback, Duration searchTime) {
    }

    record Candidate(String name, List<RouteSchedule> routes, PlanScore score) {
    }

    private final WorkdaySolver solver;

    public WarmStartSearch() {
        this(new WorkdaySolver());
    }

    public WarmStartSearch(WorkdaySolver solver) {
        this.solver = solver;
    }

    public Outcome search(WorkdayPlan problem, Map<String, List<RouteSchedule>> baselines, Duration timeLimit) {
        long startNanos = System.nanoTime();
        Candidate start = bestGreedyPlan(problem, baselines);
        Duration left = timeLimit.minusNanos(System.nanoTime() - startNanos).truncatedTo(ChronoUnit.MILLIS);
        var termination = new TerminationConfig()
                .withSpentLimit(left.compareTo(MIN_SOLVE_TIME) > 0 ? left : MIN_SOLVE_TIME);
        return improve(problem, start, termination, startNanos);
    }

    public Outcome search(WorkdayPlan problem, Map<String, List<RouteSchedule>> baselines,
            TerminationConfig termination) {
        long startNanos = System.nanoTime();
        return improve(problem, bestGreedyPlan(problem, baselines), termination, startNanos);
    }

    private Outcome improve(WorkdayPlan problem, Candidate start, TerminationConfig termination, long startNanos) {
        var seeded = new WorkdayPlan(
                start.routes().stream().map(route -> route.group().withRoute(route.tasks())).toList(),
                problem.getTasks());
        WorkdayPlan solved = solver.solve(seeded, termination).plan();
        return keepBetter(start, solved, Duration.ofNanos(System.nanoTime() - startNanos));
    }

    static Outcome keepBetter(Candidate start, WorkdayPlan solved, Duration searchTime) {
        List<RouteSchedule> routes = solved.getGroups().stream()
                .map(group -> RouteSchedule.of(group, group.getTasks()))
                .toList();
        if (PlanScore.of(routes).compareTo(start.score()) >= 0) {
            return new Outcome(routes, solved.getScore(), start.name(), null, searchTime);
        }
        var greedyScore = HardMediumSoftLongScore.of(0, start.score().valueCm2(), -start.score().penalty());
        return new Outcome(start.routes(), greedyScore, start.name(), start.name(), searchTime);
    }

    private static Candidate bestGreedyPlan(WorkdayPlan problem, Map<String, List<RouteSchedule>> baselines) {
        var plans = new LinkedHashMap<>(baselines);
        plans.put(VALUE_PER_MINUTE, new ValuePerMinute().dispatch(problem.getGroups(), problem.getTasks()));
        return plans.entrySet().stream()
                .map(plan -> new Candidate(plan.getKey(), plan.getValue(), PlanScore.of(plan.getValue())))
                .max(Comparator.comparing(Candidate::score))
                .orElseThrow();
    }
}
