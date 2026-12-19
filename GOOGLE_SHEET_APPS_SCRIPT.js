// Paste this into Extensions -> Apps Script of the Property Dealer's Google Sheet,
// then Deploy -> New deployment -> Web app (Who has access: Anyone).
// Copy the Web App URL into .env or Render Environment as GOOGLE_SHEET_WEBHOOK_URL.

function doPost(e) {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var data = JSON.parse(e.postData.contents);
  var entity = data.entity || "visit";
  var action = data.action || "create";

  if (entity === "lead") {
    var leadSheet = ss.getSheetByName("Leads") || ss.insertSheet("Leads");
    if (leadSheet.getLastRow() === 0) {
      leadSheet.appendRow([
        "Lead ID", "Updated At", "Name", "Phone", "Locality",
        "Property Type", "Budget", "Shifting Date", "Score", "Lead Tag", "Property ID", "Status"
      ]);
    }
    var rows = leadSheet.getDataRange().getValues();
    var foundRow = -1;
    for (var i = 1; i < rows.length; i++) {
      if (rows[i][0] === data.lead_id) {
        foundRow = i + 1;
        break;
      }
    }
    var rowValues = [
      data.lead_id, data.updated_at, data.lead_name, data.phone, data.locality,
      data.property_type, data.budget_monthly, data.shifting_date, data.score,
      data.lead_tag, data.property_id, data.status
    ];
    if (foundRow > 0) {
      leadSheet.getRange(foundRow, 1, 1, rowValues.length).setValues([rowValues]);
    } else {
      leadSheet.appendRow(rowValues);
    }
  } else {
    var visitSheet = ss.getSheetByName("Site_Visits") || ss.getActiveSheet();
    if (visitSheet.getLastRow() === 0) {
      visitSheet.appendRow([
        "Visit ID", "Created At", "Lead Name", "Phone", "Property ID",
        "Property Title", "Locality", "Rent", "Visit Date", "Visit Time",
        "Shifting Date", "Lead Tag", "Google Maps", "Status"
      ]);
    }
    if (action === "create") {
      visitSheet.appendRow([
        data.visit_id, data.created_at, data.lead_name, data.phone, data.property_id,
        data.property_title, data.locality, data.rent_monthly, data.preferred_date,
        data.preferred_time, data.shifting_date, data.lead_tag, data.google_maps_url, data.status
      ]);
    } else {
      var vRows = visitSheet.getDataRange().getValues();
      for (var j = 1; j < vRows.length; j++) {
        if (vRows[j][0] === data.visit_id) {
          visitSheet.getRange(j + 1, 9).setValue(data.preferred_date);
          visitSheet.getRange(j + 1, 10).setValue(data.preferred_time);
          visitSheet.getRange(j + 1, 14).setValue(data.status);
          break;
        }
      }
    }
  }

  return ContentService.createTextOutput(JSON.stringify({ ok: true }))
    .setMimeType(ContentService.MimeType.JSON);
}
