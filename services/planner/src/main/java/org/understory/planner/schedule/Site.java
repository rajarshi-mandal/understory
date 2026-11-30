package org.understory.planner.schedule;

import java.util.Collection;

import org.understory.planner.domain.WorkGroup;
import org.understory.planner.graph.Location;

public record Site(Location pile, int people, long lastReturnSecond, long loadingPersonSeconds, long budgetSeconds) {

    public static Site ofGroups(Location pile, Collection<WorkGroup> groups) {
        return new Site(pile,
                groups.stream().mapToInt(WorkGroup::size).sum(),
                groups.stream().mapToLong(WorkGroup::getReturnSecond).max().orElse(0),
                groups.stream().mapToLong(WorkGroup::getDumpsterSeconds).sum(),
                groups.stream().mapToLong(WorkGroup::getAvailableSeconds).max().orElse(0));
    }

    public static Site ofRoutes(Location pile, Collection<RouteSchedule> routes) {
        return new Site(pile,
                routes.stream().mapToInt(route -> route.group().size()).sum(),
                routes.stream().mapToLong(RouteSchedule::returnSecond).max().orElse(0),
                routes.stream().mapToLong(RouteSchedule::dumpsterSeconds).sum(),
                routes.stream().mapToLong(route -> route.group().getAvailableSeconds()).max().orElse(0));
    }

    public long loadingSeconds() {
        return people == 0 ? 0 : Math.ceilDiv(loadingPersonSeconds, people);
    }

    public long endSecond() {
        return lastReturnSecond + loadingSeconds();
    }

    public long overrunSeconds() {
        return Math.max(0, endSecond() - budgetSeconds);
    }

    public long personSeconds() {
        return people * endSecond();
    }
}
