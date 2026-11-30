package org.understory.planner.baseline;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.OptionalLong;

import org.understory.planner.domain.Task;
import org.understory.planner.domain.WorkGroup;
import org.understory.planner.graph.Location;
import org.understory.planner.schedule.RouteSchedule;

final class PartialRoute {

    private final WorkGroup group;
    private final Pile pile;
    private final List<Task> tasks = new ArrayList<>();
    private Location position;
    private long clock;

    private PartialRoute(WorkGroup group, Pile pile) {
        this.group = group;
        this.pile = pile;
        this.position = group.getStart();
    }

    static List<PartialRoute> forGroups(List<WorkGroup> groups) {
        var piles = new LinkedHashMap<Location, Pile>();
        var routes = new ArrayList<PartialRoute>(groups.size());
        for (WorkGroup group : groups) {
            var route = new PartialRoute(group, piles.computeIfAbsent(group.getEnd(), end -> new Pile()));
            route.pile.add(route);
            routes.add(route);
        }
        return routes;
    }

    static List<RouteSchedule> appendInOrder(List<WorkGroup> groups, List<Task> orderedTasks) {
        List<PartialRoute> routes = forGroups(groups);
        for (Task task : orderedTasks) {
            PartialRoute soonest = null;
            long soonestStart = Long.MAX_VALUE;
            for (PartialRoute route : routes) {
                OptionalLong start = route.startIfAppended(task);
                if (start.isPresent() && start.getAsLong() < soonestStart) {
                    soonest = route;
                    soonestStart = start.getAsLong();
                }
            }
            if (soonest != null) {
                soonest.append(task);
            }
        }
        return schedules(routes);
    }

    static List<RouteSchedule> schedules(List<PartialRoute> routes) {
        return routes.stream().map(route -> RouteSchedule.of(route.group, route.tasks)).toList();
    }

    OptionalLong startIfAppended(Task task) {
        if (!group.isQualifiedFor(task)) {
            return OptionalLong.empty();
        }
        long arrival = clock + walkSecondsTo(task);
        long departure = task.departureSecondFor(arrival, group.size());
        long back = departure + task.getLocation().walkSecondsTo(group.getEnd());
        boolean late = task.lateSecondsFor(departure) > 0;
        boolean overBudget = back > group.getAvailableSeconds()
                || !pile.endsInTime(this, back, task.getEffort().dumpsterSeconds());
        return late || overBudget ? OptionalLong.empty() : OptionalLong.of(task.startSecondFor(arrival));
    }

    void append(Task task) {
        clock = task.departureSecondFor(clock + walkSecondsTo(task), group.size());
        position = task.getLocation();
        tasks.add(task);
        pile.dumpsterSeconds += task.getEffort().dumpsterSeconds();
    }

    long walkSecondsTo(Task task) {
        return position.walkSecondsTo(task.getLocation());
    }

    long clock() {
        return clock;
    }

    long returnSecond() {
        return clock + position.walkSecondsTo(group.getEnd());
    }

    private static final class Pile {

        private final List<PartialRoute> routes = new ArrayList<>();
        private int people;
        private long budgetSeconds;
        private long dumpsterSeconds;

        void add(PartialRoute route) {
            routes.add(route);
            people += route.group.size();
            budgetSeconds = Math.max(budgetSeconds, route.group.getAvailableSeconds());
        }

        boolean endsInTime(PartialRoute route, long back, long moreDumpsterSeconds) {
            long lastReturn = back;
            for (PartialRoute other : routes) {
                if (other != route) {
                    lastReturn = Math.max(lastReturn, other.returnSecond());
                }
            }
            return lastReturn + Math.ceilDiv(dumpsterSeconds + moreDumpsterSeconds, people) <= budgetSeconds;
        }
    }
}
