package org.understory.planner.solver;

import ai.timefold.solver.core.api.score.buildin.hardmediumsoftlong.HardMediumSoftLongScore;
import ai.timefold.solver.core.api.score.stream.Constraint;
import ai.timefold.solver.core.api.score.stream.ConstraintCollectors;
import ai.timefold.solver.core.api.score.stream.ConstraintFactory;
import ai.timefold.solver.core.api.score.stream.ConstraintProvider;

import org.understory.planner.domain.Task;
import org.understory.planner.domain.WorkGroup;
import org.understory.planner.schedule.Site;

public final class WorkdayConstraints implements ConstraintProvider {

    public static final String SKILL_MISMATCH = "Skill mismatch";
    public static final String TIME_BUDGET_OVERRUN = "Time budget overrun";
    public static final String DAY_OVERRUN = "Day overrun";
    public static final String TIME_WINDOW_MISSED = "Time window missed";
    public static final String COLLECTED_VALUE = "Collected value";
    public static final String TIME_ON_SITE = "Time on site";
    public static final String WALKING_TIME = "Walking time";

    @Override
    public Constraint[] defineConstraints(ConstraintFactory factory) {
        return new Constraint[] {
                skillMismatch(factory),
                timeBudgetOverrun(factory),
                dayOverrun(factory),
                timeWindowMissed(factory),
                collectedValue(factory),
                timeOnSite(factory),
                walkingTime(factory)
        };
    }

    Constraint skillMismatch(ConstraintFactory factory) {
        return factory.forEach(Task.class)
                .filter(task -> !task.getGroup().isQualifiedFor(task))
                .penalizeLong(HardMediumSoftLongScore.ONE_HARD, Task::getWorkSeconds)
                .asConstraint(SKILL_MISMATCH);
    }

    Constraint timeBudgetOverrun(ConstraintFactory factory) {
        return factory.forEach(WorkGroup.class)
                .filter(group -> group.getOverrunSeconds() > 0)
                .penalizeLong(HardMediumSoftLongScore.ONE_HARD, WorkGroup::getOverrunSeconds)
                .asConstraint(TIME_BUDGET_OVERRUN);
    }

    Constraint dayOverrun(ConstraintFactory factory) {
        return factory.forEach(WorkGroup.class)
                .groupBy(WorkGroup::getEnd, ConstraintCollectors.toList())
                .filter((pile, groups) -> Site.ofGroups(pile, groups).overrunSeconds() > 0)
                .penalizeLong(HardMediumSoftLongScore.ONE_HARD,
                        (pile, groups) -> Site.ofGroups(pile, groups).overrunSeconds())
                .asConstraint(DAY_OVERRUN);
    }

    Constraint timeWindowMissed(ConstraintFactory factory) {
        return factory.forEach(Task.class)
                .filter(task -> task.getLateSeconds() > 0)
                .penalizeLong(HardMediumSoftLongScore.ONE_HARD, Task::getLateSeconds)
                .asConstraint(TIME_WINDOW_MISSED);
    }

    Constraint collectedValue(ConstraintFactory factory) {
        return factory.forEach(Task.class)
                .rewardLong(HardMediumSoftLongScore.ONE_MEDIUM, Task::getValueCm2)
                .asConstraint(COLLECTED_VALUE);
    }

    Constraint timeOnSite(ConstraintFactory factory) {
        return factory.forEach(WorkGroup.class)
                .groupBy(WorkGroup::getEnd, ConstraintCollectors.toList())
                .penalizeLong(HardMediumSoftLongScore.ONE_SOFT,
                        (pile, groups) -> Site.ofGroups(pile, groups).personSeconds())
                .asConstraint(TIME_ON_SITE);
    }

    Constraint walkingTime(ConstraintFactory factory) {
        return factory.forEach(WorkGroup.class)
                .penalizeLong(HardMediumSoftLongScore.ONE_SOFT, group -> group.size() * group.getWalkSeconds())
                .asConstraint(WALKING_TIME);
    }
}
