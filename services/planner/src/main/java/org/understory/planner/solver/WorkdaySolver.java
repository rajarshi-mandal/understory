package org.understory.planner.solver;

import java.time.Duration;

import ai.timefold.solver.core.api.solver.SolverConfigOverride;
import ai.timefold.solver.core.api.solver.SolverFactory;
import ai.timefold.solver.core.config.localsearch.LocalSearchPhaseConfig;
import ai.timefold.solver.core.config.localsearch.decider.acceptor.LocalSearchAcceptorConfig;
import ai.timefold.solver.core.config.localsearch.decider.forager.LocalSearchForagerConfig;
import ai.timefold.solver.core.config.solver.SolverConfig;
import ai.timefold.solver.core.config.solver.termination.TerminationConfig;

import org.understory.planner.domain.Task;
import org.understory.planner.domain.WorkGroup;
import org.understory.planner.domain.WorkdayPlan;

public final class WorkdaySolver {

    public static final Duration DEFAULT_TIME_LIMIT = Duration.ofSeconds(5);

    static final String STARTING_TEMPERATURE = "0hard/2000000medium/6000soft";

    private final SolverFactory<WorkdayPlan> factory;

    public WorkdaySolver() {
        this(config());
    }

    public WorkdaySolver(SolverConfig config) {
        this.factory = SolverFactory.create(config);
    }

    public static SolverConfig config() {
        return new SolverConfig()
                .withSolutionClass(WorkdayPlan.class)
                .withEntityClasses(WorkGroup.class, Task.class)
                .withConstraintProviderClass(WorkdayConstraints.class)
                .withPhases(new LocalSearchPhaseConfig()
                        .withAcceptorConfig(new LocalSearchAcceptorConfig()
                                .withSimulatedAnnealingStartingTemperature(STARTING_TEMPERATURE))
                        .withForagerConfig(new LocalSearchForagerConfig().withAcceptedCountLimit(1)))
                .withTerminationSpentLimit(DEFAULT_TIME_LIMIT);
    }

    public Result solve(WorkdayPlan problem, TerminationConfig termination) {
        var solver = factory.buildSolver(new SolverConfigOverride<WorkdayPlan>().withTerminationConfig(termination));
        long startNanos = System.nanoTime();
        WorkdayPlan best = solver.solve(problem);
        return new Result(best, Duration.ofNanos(System.nanoTime() - startNanos));
    }

    public record Result(WorkdayPlan plan, Duration solveTime) {
    }
}
