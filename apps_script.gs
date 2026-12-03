// Paste this in your Google Sheet: Extensions -> Apps Script
// Sheet tab must be named "Orders" with headings:
// Time, Name, Phone, City, Address, Product, Size, Colour, Qty, Total, Notes, Status
function doPost(e) {
  var sheet = SpreadsheetApp.getActiveSpreadsheet().getSheetByName("Orders");
  var d = JSON.parse(e.postData.contents);
  sheet.appendRow([new Date(), d.name, d.phone, d.city, d.address,
                   d.product, d.size, d.color, d.qty, d.total, d.notes, "New"]);
  return ContentService.createTextOutput(JSON.stringify({ok: true}))
    .setMimeType(ContentService.MimeType.JSON);
}
