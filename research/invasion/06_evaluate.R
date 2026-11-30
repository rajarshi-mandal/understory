INVASION_DIR <- dirname(normalizePath(sub("^--file=", "", grep("^--file=", commandArgs(), value = TRUE))))
source(file.path(INVASION_DIR, "R/common.R"))
suppressPackageStartupMessages({
  library(pROC)
  library(jsonlite)
})
towns <- read_csv(file.path(PROCESSED, "towns.csv"), show_col_types = FALSE)
static <- read_csv(file.path(PROCESSED, "town_covariates.csv"), show_col_types = FALSE)
backtest <- readRDS(fit_path("backtest_full"))
forecast <- readRDS(fit_path("forecast_full"))
y <- backtest$new$y
p <- colMeans(backtest$p_new)
ci <- as.numeric(ci.auc(roc(y, p, quiet = TRUE, direction = "<"), method = "delong"))
lead <- towns |>
  filter(slf_status == "infested") |>
  left_join(select(static, idx, inat_first_year), by = "idx") |>
  mutate(lead_years = slf_year_listed - inat_first_year,
         timing = case_when(is.na(lead_years) ~ "no iNat sighting", lead_years > 0 ~ "iNat first",
                            lead_years == 0 ~ "same year", TRUE ~ "MDAR first"))
forecast_table <- forecast$new |>
  select(idx, town, nbr_infested, dist_nearest_km, inat_prior) |>
  mutate(p_mean = colMeans(forecast$p_new),
         p_lo90 = apply(forecast$p_new, 2, quantile, 0.05),
         p_hi90 = apply(forecast$p_new, 2, quantile, 0.95)) |>
  left_join(select(towns, idx, county, ma05, slf_status), by = "idx") |>
  arrange(desc(p_mean)) |>
  mutate(rank = row_number())
round_df <- \(d) mutate(d, across(where(is.double), \(x) signif(x, 4)))
dir.create(RESULTS, recursive = TRUE, showWarnings = FALSE)
write_csv(round_df(forecast_table), file.path(RESULTS, "forecast_table.csv"))
bedford <- filter(forecast_table, town == "Bedford")
summary <- list(
  backtest = list(test_towns = length(y), listed_2026 = sum(y), full_auc = ci[2], full_auc_ci95 = ci[c(1, 3)],
                  full_expected_listed = sum(p),
                  full_listed_ci90 = unname(quantile(backtest$n_new_listed, c(0.05, 0.95)))),
  lead_time = list(
    infested_towns = nrow(lead), by_timing = as.list(table(lead$timing)),
    median_lead_when_inat_first = median(filter(lead, lead_years > 0)$lead_years)
  ),
  forecast_2027 = list(
    towns_at_risk = nrow(forecast_table), expected_new = mean(forecast$n_new_listed),
    new_ci90 = unname(quantile(forecast$n_new_listed, c(0.05, 0.95))),
    bedford = list(p = bedford$p_mean, ci90 = c(bedford$p_lo90, bedford$p_hi90), rank = bedford$rank)
  )
)
write_json(summary, file.path(RESULTS, "summary.json"), auto_unbox = TRUE, digits = 4, pretty = TRUE)
