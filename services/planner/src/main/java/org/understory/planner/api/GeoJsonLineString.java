package org.understory.planner.api;

import java.util.List;

public record GeoJsonLineString(String type, List<double[]> coordinates) {

    public static final String TYPE = "LineString";

    public static GeoJsonLineString of(List<double[]> coordinates) {
        return new GeoJsonLineString(TYPE, coordinates);
    }
}
