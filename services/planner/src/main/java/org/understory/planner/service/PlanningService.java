package org.understory.planner.service;

import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CompletionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import org.understory.planner.api.PlanRequest;
import org.understory.planner.api.PlanResponse;
import org.understory.planner.baseline.Baselines;
import org.understory.planner.domain.WorkGroup;
import org.understory.planner.domain.WorkdayPlan;
import org.understory.planner.schedule.PlanScore;
import org.understory.planner.schedule.PlanTotals;
import org.understory.planner.schedule.RouteSchedule;
import org.understory.planner.solver.WarmStartSearch;

public final class PlanningService {

    private static final Logger LOG = LoggerFactory.getLogger(PlanningService.class);

    private static final ExecutorService SOLVERS = Executors.newFixedThreadPool(
            Runtime.getRuntime().availableProcessors(), runnable -> {
                Thread thread = new Thread(runnable, "split-solver");
                thread.setDaemon(true);
                return thread;
            });

    record Solved(WorkdayProblem.Option option, Map<String, List<RouteSchedule>> baselines,
            WarmStartSearch.Outcome outcome, PlanScore score) {
    }

    private final WarmStartSearch search;

    public PlanningService() {
        this(new WarmStartSearch());
    }

    public PlanningService(WarmStartSearch search) {
        this.search = search;
    }

    public PlanResponse plan(PlanRequest request) {
        WorkdayProblem problem = ProblemBuilder.build(request);
        List<Solved> solved = solveAll(problem.options(), problem.timeLimit());
        Solved best = solved.getFirst();
        for (Solved candidate : solved) {
            if (candidate.score().compareTo(best.score()) > 0) {
                best = candidate;
            }
        }
        PlanResponse response = ResponseBuilder.build(problem, best, solved);
        LOG.info("Planned {} people in {} group(s) (best of {} split(s)) x {} candidate tasks in {} ms from {}{}:"
                + " {} m² prevented (baselines {}), day ends at {} min, score {}",
                response.day().people(), best.option().groups().size(), solved.size(),
                best.option().plan().getTasks().size(), best.outcome().searchTime().toMillis(),
                best.outcome().warmStart(), best.outcome().fallback() == null ? "" : " (fallback)",
                response.metrics().totals().valueM2(), baselineValues(response), response.day().endMin(),
                best.outcome().score());
        return response;
    }

    private List<Solved> solveAll(List<WorkdayProblem.Option> options, Duration timeLimit) {
        if (options.size() == 1) {
            return List.of(solve(options.getFirst(), timeLimit));
        }
        List<CompletableFuture<Solved>> futures = options.stream()
                .map(option -> CompletableFuture.supplyAsync(() -> solve(option, timeLimit), SOLVERS))
                .toList();
        try {
            return futures.stream().map(CompletableFuture::join).toList();
        } catch (CompletionException e) {
            throw e.getCause() instanceof RuntimeException cause ? cause : e;
        }
    }

    private Solved solve(WorkdayProblem.Option option, Duration timeLimit) {
        WorkdayPlan plan = option.plan();
        List<WorkGroup> groups = plan.getGroups();
        Map<String, List<RouteSchedule>> baselines = Baselines.run(groups, plan.getTasks());
        WarmStartSearch.Outcome outcome = search.search(plan, baselines, timeLimit);
        return new Solved(option, baselines, outcome, PlanScore.of(outcome.routes()));
    }

    private static String baselineValues(PlanResponse response) {
        var summary = new StringBuilder();
        for (Map.Entry<String, PlanTotals> baseline : response.metrics().baselines().entrySet()) {
            summary.append(summary.isEmpty() ? "" : ", ")
                    .append(baseline.getKey()).append(' ').append(baseline.getValue().valueM2());
        }
        return summary.toString();
    }
}
