package org.understory.planner.domain;

import ai.timefold.solver.core.api.domain.entity.PlanningEntity;
import ai.timefold.solver.core.api.domain.lookup.PlanningId;
import ai.timefold.solver.core.api.domain.variable.InverseRelationShadowVariable;
import ai.timefold.solver.core.api.domain.variable.PreviousElementShadowVariable;
import ai.timefold.solver.core.api.domain.variable.ShadowSources;
import ai.timefold.solver.core.api.domain.variable.ShadowVariable;

import org.understory.planner.graph.Location;

@PlanningEntity
public class Task {

    public static final long CM2_PER_M2 = 10_000;

    @PlanningId
    private String patchId;
    private String species;
    private Location location;
    private Effort effort;
    private double valueM2;
    private long valueCm2;
    private Skill requiredSkill;
    private TimeWindow window;

    @InverseRelationShadowVariable(sourceVariableName = "tasks")
    private WorkGroup group;

    @PreviousElementShadowVariable(sourceVariableName = "tasks")
    private Task previousTask;

    @ShadowVariable(supplierName = "arrivalSecondSupplier")
    private Long arrivalSecond;

    Task() {
    }

    public Task(String patchId, String species, Location location, long workSeconds, double valueM2,
            Skill requiredSkill, TimeWindow window) {
        this(patchId, species, location, Effort.solo(workSeconds), valueM2, requiredSkill, window);
    }

    public Task(String patchId, String species, Location location, Effort effort, double valueM2,
            Skill requiredSkill, TimeWindow window) {
        this.patchId = patchId;
        this.species = species;
        this.location = location;
        this.effort = effort;
        this.valueM2 = valueM2;
        this.valueCm2 = Math.round(valueM2 * CM2_PER_M2);
        this.requiredSkill = requiredSkill;
        this.window = window;
    }

    @ShadowSources({"group", "previousTask.arrivalSecond"})
    Long arrivalSecondSupplier() {
        if (group == null) {
            return null;
        }
        return previousTask == null
                ? group.getStart().walkSecondsTo(location)
                : previousTask.departureSecondFor(previousTask.arrivalSecond, group.size())
                        + previousTask.location.walkSecondsTo(location);
    }

    public int workersFrom(int groupSize) {
        return effort.workersFrom(groupSize);
    }

    public long workSecondsFor(int groupSize) {
        return effort.secondsFor(groupSize);
    }

    public long startSecondFor(long arrivalSecond) {
        return window == null ? arrivalSecond : Math.max(arrivalSecond, window.openSecond());
    }

    public long departureSecondFor(long arrivalSecond, int groupSize) {
        return startSecondFor(arrivalSecond) + workSecondsFor(groupSize);
    }

    public long lateSecondsFor(long departureSecond) {
        return window == null ? 0 : Math.max(0, departureSecond - window.closeSecond());
    }

    public long getArrivalSecond() {
        return arrivalSecond;
    }

    public long getWorkSeconds() {
        return workSecondsFor(group.size());
    }

    public long getDepartureSecond() {
        return departureSecondFor(arrivalSecond, group.size());
    }

    public long getLateSeconds() {
        return lateSecondsFor(getDepartureSecond());
    }

    public String getPatchId() {
        return patchId;
    }

    public String getSpecies() {
        return species;
    }

    public Location getLocation() {
        return location;
    }

    public Effort getEffort() {
        return effort;
    }

    public double getValueM2() {
        return valueM2;
    }

    public long getValueCm2() {
        return valueCm2;
    }

    public Skill getRequiredSkill() {
        return requiredSkill;
    }

    public WorkGroup getGroup() {
        return group;
    }

    @Override
    public String toString() {
        return patchId;
    }
}
