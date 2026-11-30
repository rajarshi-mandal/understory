package org.understory.planner.baseline;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import org.understory.planner.domain.Task;
import org.understory.planner.domain.WorkGroup;
import org.understory.planner.graph.Location;
import org.understory.planner.schedule.RouteSchedule;
import org.understory.planner.schedule.Site;

public final class ValuePerMinute implements Dispatcher {

    private record Insertion(int routeIndex, RouteSchedule route, Task task, double valuePerSecond) {
    }

    @Override
    public List<RouteSchedule> dispatch(List<WorkGroup> groups, List<Task> tasks) {
        var routes = new ArrayList<RouteSchedule>();
        groups.forEach(group -> routes.add(RouteSchedule.of(group, List.of())));
        var remaining = new ArrayList<>(tasks);
        Insertion best;
        while ((best = bestInsertion(routes, remaining)) != null) {
            routes.set(best.routeIndex(), best.route());
            remaining.remove(best.task());
        }
        return routes;
    }

    private static Insertion bestInsertion(List<RouteSchedule> routes, List<Task> remaining) {
        var byPile = new LinkedHashMap<Location, List<RouteSchedule>>();
        routes.forEach(route -> byPile.computeIfAbsent(route.group().getEnd(), pile -> new ArrayList<>()).add(route));
        Map<Location, Site> sites = new LinkedHashMap<>();
        byPile.forEach((pile, atPile) -> sites.put(pile, Site.ofRoutes(pile, atPile)));
        long[] othersReturn = new long[routes.size()];
        for (int r = 0; r < routes.size(); r++) {
            RouteSchedule route = routes.get(r);
            othersReturn[r] = byPile.get(route.group().getEnd()).stream()
                    .filter(other -> other != route)
                    .mapToLong(RouteSchedule::returnSecond)
                    .max().orElse(0);
        }
        Insertion best = null;
        for (Task task : remaining) {
            for (int r = 0; r < routes.size(); r++) {
                RouteSchedule route = routes.get(r);
                if (!route.group().isQualifiedFor(task)) {
                    continue;
                }
                Site site = sites.get(route.group().getEnd());
                long loadingAfter = Math.ceilDiv(site.loadingPersonSeconds() + task.getEffort().dumpsterSeconds(),
                        site.people());
                List<Task> current = route.tasks();
                for (int position = 0; position <= current.size(); position++) {
                    var candidate = new ArrayList<>(current);
                    candidate.add(position, task);
                    RouteSchedule extended = RouteSchedule.of(route.group(), candidate);
                    if (!extended.isFeasible()
                            || Math.max(othersReturn[r], extended.returnSecond()) + loadingAfter
                                    > site.budgetSeconds()) {
                        continue;
                    }
                    long extraPersonSeconds = route.group().size() * (extended.returnSecond() - route.returnSecond())
                            + site.people() * (loadingAfter - site.loadingSeconds());
                    double valuePerSecond = task.getValueM2() / Math.max(1, extraPersonSeconds);
                    if (best == null || valuePerSecond > best.valuePerSecond()) {
                        best = new Insertion(r, extended, task, valuePerSecond);
                    }
                }
            }
        }
        return best;
    }
}
