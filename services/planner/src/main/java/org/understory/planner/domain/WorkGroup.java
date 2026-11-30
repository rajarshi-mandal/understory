package org.understory.planner.domain;

import java.util.ArrayList;
import java.util.EnumSet;
import java.util.List;
import java.util.Set;

import ai.timefold.solver.core.api.domain.entity.PlanningEntity;
import ai.timefold.solver.core.api.domain.lookup.PlanningId;
import ai.timefold.solver.core.api.domain.variable.PlanningListVariable;

import org.understory.planner.graph.Location;

@PlanningEntity
public class WorkGroup {

    @PlanningId
    private String id;
    private String name;
    private List<Member> members;
    private Set<Skill> skills;
    private Location start;
    private Location end;
    private long availableSeconds;

    @PlanningListVariable(allowsUnassignedValues = true)
    private List<Task> tasks = new ArrayList<>();

    WorkGroup() {
    }

    public WorkGroup(String id, String name, List<Member> members, Location start, Location end) {
        if (members.isEmpty()) {
            throw new IllegalArgumentException("Work group %s has no members".formatted(id));
        }
        this.id = id;
        this.name = name;
        this.members = List.copyOf(members);
        this.skills = EnumSet.noneOf(Skill.class);
        members.forEach(member -> skills.addAll(member.skills()));
        this.start = start;
        this.end = end;
        this.availableSeconds = members.stream().mapToLong(Member::availableSeconds).min().orElseThrow();
    }

    public static WorkGroup solo(String id, String name, Set<Skill> skills, Location start, Location end,
            long availableSeconds) {
        return new WorkGroup(id, name, List.of(new Member(id, name, skills, availableSeconds)), start, end);
    }

    public WorkGroup withRoute(List<Task> route) {
        var copy = new WorkGroup(id, name, members, start, end);
        copy.tasks.addAll(route);
        return copy;
    }

    public int size() {
        return members.size();
    }

    public boolean isQualifiedFor(Task task) {
        return task.getRequiredSkill() == null || skills.contains(task.getRequiredSkill());
    }

    public long getReturnSecond() {
        if (tasks.isEmpty()) {
            return start.walkSecondsTo(end);
        }
        Task last = tasks.getLast();
        return last.departureSecondFor(last.getArrivalSecond(), size()) + last.getLocation().walkSecondsTo(end);
    }

    public long getOverrunSeconds() {
        return Math.max(0, getReturnSecond() - availableSeconds);
    }

    public long getWalkSeconds() {
        long total = 0;
        Location at = start;
        for (Task task : tasks) {
            total += at.walkSecondsTo(task.getLocation());
            at = task.getLocation();
        }
        return total + at.walkSecondsTo(end);
    }

    public long getDumpsterSeconds() {
        return tasks.stream().mapToLong(task -> task.getEffort().dumpsterSeconds()).sum();
    }

    public String getId() {
        return id;
    }

    public String getName() {
        return name;
    }

    public List<Member> getMembers() {
        return members;
    }

    public Location getStart() {
        return start;
    }

    public Location getEnd() {
        return end;
    }

    public long getAvailableSeconds() {
        return availableSeconds;
    }

    public List<Task> getTasks() {
        return tasks;
    }

    @Override
    public String toString() {
        return id;
    }
}
