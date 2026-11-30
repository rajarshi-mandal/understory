INVASION_DIR <- dirname(normalizePath(sub("^--file=", "", grep("^--file=", commandArgs(), value = TRUE))))
source(file.path(INVASION_DIR, "R/common.R"))
suppressPackageStartupMessages({
  library(ggplot2)
  library(ggrepel)
  library(sf)
  library(jsonlite)
})

FONT_DIR <- file.path(PROCESSED, "sources/fonts")
register <- function(name, plain, bold) {
  paths <- file.path(FONT_DIR, c(plain, bold))
  if (!all(file.exists(paths))) return("Helvetica")
  systemfonts::register_font(name, plain = paths[1], bold = paths[2])
  name
}
SANS <- register("Inter", "Inter-400.ttf", "Inter-600.ttf")
SERIF <- register("Fraunces", "Fraunces-400.ttf", "Fraunces-600.ttf")
MONO <- register("JetBrains Mono", "JetBrainsMono-400.ttf", "JetBrainsMono-500.ttf")
HAIRLINE <- 0.26
LINE <- 0.53

theme_understory <- function(base_size = 10) {
  theme_minimal(base_size = base_size, base_family = SANS) %+replace%
    theme(
      plot.background = element_rect(fill = CHART$surface, colour = NA),
      panel.background = element_rect(fill = CHART$surface, colour = NA),
      panel.grid.major = element_line(colour = CHART$grid, linewidth = HAIRLINE),
      panel.grid.minor = element_blank(),
      axis.text = element_text(family = MONO, colour = CHART$text_secondary, size = rel(0.8)),
      axis.title = element_text(colour = CHART$text_secondary, size = rel(0.9)),
      axis.title.x = element_text(colour = CHART$text_secondary, size = rel(0.9), margin = margin(t = 6)),
      axis.title.y = element_text(colour = CHART$text_secondary, size = rel(0.9), angle = 90, margin = margin(r = 6)),
      plot.title = element_text(family = SERIF, face = "bold", size = rel(1.55), colour = CHART$text,
                                hjust = 0, margin = margin(b = 4)),
      plot.subtitle = element_text(colour = CHART$text_secondary, size = rel(0.95), hjust = 0,
                                   lineheight = 1.2, margin = margin(b = 10)),
      plot.caption = element_text(colour = CHART$text_muted, size = rel(0.75), hjust = 0,
                                  lineheight = 1.2, margin = margin(t = 10)),
      plot.title.position = "plot",
      plot.caption.position = "plot",
      legend.text = element_text(colour = CHART$text, size = rel(0.85)),
      legend.title = element_text(colour = CHART$text_secondary, size = rel(0.85)),
      strip.text = element_text(colour = CHART$text, face = "bold", hjust = 0),
      plot.margin = margin(14, 18, 10, 14)
    )
}
theme_map <- function() {
  theme_understory() %+replace%
    theme(axis.text = element_blank(), axis.title.x = element_blank(), axis.title.y = element_blank(),
          panel.grid.major = element_blank(),
          legend.position = "bottom", legend.direction = "horizontal")
}
pct <- \(x, digits = 0) sprintf(paste0("%.", digits, "f%%"), 100 * x)
read_result <- \(name) read_csv(file.path(RESULTS, paste0(name, ".csv")), show_col_types = FALSE)
summary <- fromJSON(file.path(RESULTS, "summary.json"))
full_fit <- readRDS(fit_path("backtest_full"))
counts <- tibble(n = full_fit$n_new_listed)
observed_n <- summary$backtest$listed_2026
towns <- read_csv(file.path(PROCESSED, "towns.csv"), show_col_types = FALSE)
town_shapes <- st_read(file.path(ROOT, "data/external/regional/ma_towns_generalized.geojson"), quiet = TRUE) |>
  st_transform(26986) |>
  st_make_valid() |>
  inner_join(towns, by = c("TOWN" = "key"))
ma05 <- st_read(file.path(PROCESSED, "sources/congress118.geojson"), quiet = TRUE) |>
  filter(DIST_NUM == 5) |>
  st_transform(26986) |>
  st_make_valid() |>
  st_intersection(st_union(town_shapes))
town_border <- \() geom_sf(colour = CHART$surface, linewidth = 0.08)
ma05_outline <- \() geom_sf(data = ma05, fill = NA, colour = CHART$series[["full"]], linewidth = LINE * 1.2, inherit.aes = FALSE)
forecast <- read_result("forecast_table")
risk_classes <- c("< 5%", "5–15%", "15–30%", "30–50%", "≥ 50%")
forecast_map <- town_shapes |>
  left_join(select(forecast, idx, p_mean, rank), by = "idx") |>
  mutate(fill_class = case_when(
    slf_status %in% "infested" ~ "Already listed as infested",
    TRUE ~ as.character(cut(p_mean, c(0, 0.05, 0.15, 0.30, 0.50, 1), labels = risk_classes, right = FALSE))
  ), fill_class = factor(fill_class, levels = c(risk_classes, "Already listed as infested")))
labelled <- forecast_map |>
  filter(rank <= 6 | (ma05 & is.na(slf_status))) |>
  st_point_on_surface() |>
  mutate(text = sprintf("%s %s", town, pct(p_mean)))
WEB_FIGURES <- file.path(FIGURES, "web")
save_web_figure <- function(plot, name, width, height) {
  dir.create(WEB_FIGURES, recursive = TRUE, showWarnings = FALSE)
  ggsave(file.path(WEB_FIGURES, paste0(name, ".png")), plot, width = width, height = height, dpi = 300,
         device = ragg::agg_png, bg = CHART$surface)
  message("wrote figures/web/", name, ".png")
}

web_map <- ggplot(forecast_map, aes(fill = fill_class)) +
  town_border() +
  ma05_outline() +
  geom_text_repel(data = labelled, aes(label = text, geometry = geometry), stat = "sf_coordinates",
                  family = SANS, size = 3.7, colour = CHART$text, inherit.aes = FALSE,
                  bg.colour = CHART$surface, bg.r = 0.18, min.segment.length = 0, segment.colour = CHART$text_muted,
                  segment.size = HAIRLINE, box.padding = 0.5, seed = 7, max.overlaps = Inf) +
  scale_fill_manual(values = c(setNames(CHART$risk, risk_classes), "Already listed as infested" = CHART$infested),
                    drop = FALSE, name = NULL) +
  guides(fill = guide_legend(nrow = 1, override.aes = list(colour = NA))) +
  theme_map() +
  theme(legend.text = element_text(colour = CHART$text, size = 10.5), legend.key.size = unit(14, "pt"),
        plot.margin = margin(2, 2, 2, 2))
save_web_figure(web_map, "forecast_2027_map", 8, 5.3)

web_count <- ggplot(counts, aes(n)) +
  geom_histogram(binwidth = 4, boundary = 0, fill = CHART$series[["full"]], alpha = 0.28,
                 colour = CHART$surface, linewidth = LINE) +
  geom_vline(xintercept = observed_n, colour = CHART$text, linewidth = HAIRLINE * 2.5) +
  annotate("text", x = observed_n + 3, y = Inf, vjust = 1.6, hjust = 0, family = SANS, size = 4.2,
           colour = CHART$text, label = sprintf("%d towns were listed", observed_n)) +
  scale_x_continuous(expand = expansion(c(0, 0.02))) +
  scale_y_continuous(labels = NULL, expand = expansion(c(0, 0.08))) +
  labs(x = "Towns newly listed in 2026", y = NULL) +
  theme_understory(base_size = 13) +
  theme(panel.grid.major.y = element_blank(), plot.margin = margin(8, 14, 4, 12))
save_web_figure(web_count, "new_towns_2026", 7.6, 3.4)
