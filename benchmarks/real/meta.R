# Export public meta-analysis datasets and pool estimates with metafor (REML).
# Usage: Rscript meta.R export OUT_DIR | Rscript meta.R pool CSV
suppressMessages(library(metafor))
args <- commandArgs(TRUE)
if (args[1] == "export") {
  b <- escalc(measure = "RR", ai = tpos, bi = tneg, ci = cpos, di = cneg, data = dat.bcg)
  write.csv(data.frame(id = b$trial, label = paste(b$author, b$year), n = b$tpos + b$tneg + b$cpos + b$cneg,
                       yi = sprintf("%.10f", b$yi), vi = sprintf("%.10f", b$vi)),
            file.path(args[2], "bcg.csv"), row.names = FALSE)
  d <- dat.bangertdrowns2004
  write.csv(data.frame(id = d$id, label = paste(d$author, d$year), n = d$ni,
                       yi = sprintf("%.10f", d$yi), vi = sprintf("%.10f", d$vi)),
            file.path(args[2], "bangertdrowns2004.csv"), row.names = FALSE)
} else {
  d <- read.csv(args[2])
  r <- rma(yi, vi, data = d, method = "REML")
  cat(sprintf("%.6f %.6f %.6f %d\n", r$b, r$se, r$tau2, r$k))
}
