package org.understory.planner.schedule;

public final class Units {

    private Units() {
    }

    public static long seconds(double minutes) {
        return Math.round(minutes * 60);
    }

    public static double minutes(long seconds) {
        return round(seconds / 60.0, 1);
    }

    public static double round(double value, int decimals) {
        double scale = Math.pow(10, decimals);
        return Math.round(value * scale) / scale;
    }
}
