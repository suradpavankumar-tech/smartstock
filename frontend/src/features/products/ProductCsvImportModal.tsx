import React from "react";
import { createPortal } from "react-dom";
import { AlertCircle, CheckCircle2, Download, FileSpreadsheet, Upload, X } from "lucide-react";
import { CsvImportExecuteResult, CsvImportPreviewResult } from "../../types";

interface ProductCsvImportModalProps {
  isOpen: boolean;
  isKn: boolean;
  previewResult: CsvImportPreviewResult | null;
  importing: boolean;
  importError: string | null;
  importSuccessResult: CsvImportExecuteResult | null;
  onPreviewCsv: (file: File) => void;
  onExecuteImport: () => void;
  onDoneSuccess: () => void;
  onClose: () => void;
}

export const ProductCsvImportModal: React.FC<ProductCsvImportModalProps> = ({
  isOpen,
  isKn,
  previewResult,
  importing,
  importError,
  importSuccessResult,
  onPreviewCsv,
  onExecuteImport,
  onDoneSuccess,
  onClose,
}) => {
  if (!isOpen) return null;

  return createPortal(
    <div className="fixed inset-0 z-50 bg-[#080B10]/80 backdrop-blur-md flex items-center justify-center p-4 overflow-y-auto">
      <div className="liquid-modal max-w-2xl w-full p-6 text-[#F8FAFC] space-y-4 max-h-[90vh] overflow-y-auto">
        <div className="flex items-start justify-between pb-3 border-b border-white/[0.08]">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-full bg-[#080B10] border border-[#A78BFA]/40 text-[#A78BFA] flex items-center justify-center shrink-0">
              <Upload className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-[#F8FAFC]">Import Products via CSV</h3>
              <p className="text-[11px] text-[#A1AEBB] mt-0.5">
                Bulk upload store catalogue items with schema validation preview.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-[#A1AEBB] hover:text-[#F8FAFC] rounded-lg"
            aria-label="Close CSV import modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {importError && (
          <div className="p-2.5 rounded-xl bg-[#FB7185]/12 border border-[#FB7185]/35 text-[#FB7185] text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{importError}</span>
          </div>
        )}

        {importSuccessResult ? (
          <div className="p-4 rounded-xl bg-[#6EE7B7]/[0.08] border border-[#6EE7B7]/35 text-xs space-y-2">
            <div className="font-bold flex items-center gap-2 text-sm text-[#6EE7B7]">
              <CheckCircle2 className="w-5 h-5" />
              <span>Import Completed Successfully</span>
            </div>
            <div className="text-[#F8FAFC] tabular-nums">
              Imported: <strong>{importSuccessResult.imported_count}</strong> products · Rejected:{" "}
              <strong>{importSuccessResult.rejected_count}</strong> rows
            </div>
            {importSuccessResult.rejected_rows?.length > 0 && (
              <div className="mt-2 p-2.5 bg-[#080B10]/70 rounded-xl border border-white/[0.1] text-[11px] max-h-32 overflow-y-auto">
                <div className="font-semibold text-[#FB7185] mb-1">Rejected Rows:</div>
                {importSuccessResult.rejected_rows.map((r, idx) => (
                  <div key={idx} className="text-[#A1AEBB]">
                    Row {r.row_number}: {r.reason}
                  </div>
                ))}
              </div>
            )}
            <div className="pt-2 flex justify-end">
              <button
                type="button"
                onClick={onDoneSuccess}
                className="liquid-btn-primary px-4 py-2 rounded-xl text-xs font-bold"
              >
                Done
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-4 text-xs">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3.5 bg-[#6EE7B7]/[0.06] border border-[#5EEAD4]/30 rounded-xl">
              <div>
                <div className="font-bold text-[#F8FAFC] flex items-center gap-1.5">
                  <FileSpreadsheet className="w-4 h-4 text-[#6EE7B7]" />
                  <span>
                    {isKn ? "ಮಾದರಿ ಅಂಗಡಿ ಕ್ಯಾಟಲಾಗ್ (CSV)" : "Sample Real Store Catalogue (CSV)"}
                  </span>
                </div>
                <div className="text-[11px] text-[#A1AEBB] mt-0.5">
                  {isKn
                    ? "25 ನಿಜವಾದ ದಿನಸಿ ವಸ್ತುಗಳ ಬೆಲೆ ಮತ್ತು ದಾಸ್ತಾನು ವಿವರಗಳನ್ನು ಒಳಗೊಂಡಿದೆ."
                    : "Includes 25 popular Indian Kirana items with barcodes, prices, and stock."}
                </div>
              </div>
              <a
                href="/smartstock_sample_store_catalogue.csv"
                download="smartstock_sample_store_catalogue.csv"
                className="liquid-btn-primary px-3 py-1.5 rounded-xl text-xs font-bold flex items-center gap-1.5 whitespace-nowrap self-start sm:self-auto"
              >
                <Download className="w-3.5 h-3.5" />
                <span>{isKn ? "ಮಾದರಿ ಡೌನ್‌ಲೋಡ್" : "Download Sample"}</span>
              </a>
            </div>

            <p className="text-[#A1AEBB] leading-relaxed">
              Upload a CSV file containing columns: <code className="text-[#7DD3FC]">name</code>,{" "}
              <code className="text-[#7DD3FC]">selling_price</code>,{" "}
              <code className="text-[#7DD3FC]">purchase_cost</code>,{" "}
              <code className="text-[#7DD3FC]">sku</code>,{" "}
              <code className="text-[#7DD3FC]">barcode</code>,{" "}
              <code className="text-[#7DD3FC]">category</code>,{" "}
              <code className="text-[#7DD3FC]">section</code>,{" "}
              <code className="text-[#7DD3FC]">unit</code>,{" "}
              <code className="text-[#7DD3FC]">initial_stock</code>.
            </p>

            <div className="border-2 border-dashed border-white/[0.16] rounded-xl p-5 text-center bg-[#080B10]/50 hover:border-[#5EEAD4]/50 transition-colors">
              <input
                type="file"
                accept=".csv"
                onChange={(e) => e.target.files?.[0] && onPreviewCsv(e.target.files[0])}
                className="block w-full text-xs text-[#A1AEBB] file:mr-4 file:py-2 file:px-4 file:rounded-xl file:border file:border-[#5EEAD4]/40 file:text-xs file:font-semibold file:bg-[#5EEAD4]/15 file:text-[#6EE7B7] hover:file:bg-[#5EEAD4]/25 cursor-pointer"
              />
            </div>

            {previewResult && (
              <div className="space-y-3 pt-1">
                <div className="flex items-center justify-between font-bold text-xs tabular-nums">
                  <span className="text-[#F8FAFC]">
                    Total Parsed: {previewResult.total_parsed} rows
                  </span>
                  <div className="flex items-center gap-3">
                    <span className="text-[#6EE7B7]">Valid: {previewResult.valid_count}</span>
                    <span className="text-[#FB7185]">
                      Rejected: {previewResult.rejected_count}
                    </span>
                  </div>
                </div>

                <div className="max-h-48 overflow-y-auto border border-white/[0.12] rounded-xl bg-[#080B10]/60">
                  <table className="w-full text-[11px] divide-y divide-white/[0.08]">
                    <thead className="bg-[#111722] text-[#A1AEBB]">
                      <tr>
                        <th className="p-2 text-left">Product</th>
                        <th className="p-2 text-left">Category</th>
                        <th className="p-2 text-right">Cost</th>
                        <th className="p-2 text-right">Price</th>
                        <th className="p-2 text-right">Initial Stock</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.06]">
                      {previewResult.valid_preview.map((r, idx) => (
                        <tr key={idx}>
                          <td className="p-2 font-semibold text-[#F8FAFC]">{r.name}</td>
                          <td className="p-2 text-[#A1AEBB]">{r.category_name}</td>
                          <td className="p-2 text-right font-mono text-[#A1AEBB]">
                            ₹{r.purchase_cost}
                          </td>
                          <td className="p-2 text-right font-mono font-bold text-[#F8FAFC]">
                            ₹{r.selling_price}
                          </td>
                          <td className="p-2 text-right font-mono text-[#6EE7B7]">
                            {r.initial_stock ?? "—"} {r.unit}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <button
                  type="button"
                  onClick={onExecuteImport}
                  disabled={importing || previewResult.valid_count === 0}
                  className="liquid-btn-primary w-full py-2.5 rounded-xl text-xs font-bold flex items-center justify-center gap-2 disabled:opacity-50"
                >
                  <span>
                    {importing
                      ? "Importing Records..."
                      : `Confirm & Import ${previewResult.valid_count} Products`}
                  </span>
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>,
    document.body
  );
};
