# Coverage and gap review

Coverage shows which source lines ran on the target, taken from the trace and mapped to the exact AXF. Gap review is the list of lines that did not run, with the reason for each.

## Add coverage

A run adds its coverage by itself. To add a recording made by hand, import a TRACE32 `COVerage.EXPORT.ListLine` XML file for a core. The project needs the AXF of that core first.

Switch on **Full capture with no trace errors or overflow** only when the whole test was recorded without flow errors or FIFO overflows. Otherwise the recording only adds hits and proves no miss.

An export is refused when it was already imported for this core, or when it lists different code than earlier exports of the same AXF. TRACE32 gives no coverage state for a few entries. Entries without code, such as the jump table of a `switch`, are left out. The others stay unknown.

## Line states

| State | Meaning |
|---|---|
| Ran | All code of the line ran |
| Partly ran | Some of its code ran |
| Missed | Nothing ran, and every core of the view has a complete recording |
| Unknown | No complete recording yet, an overlay that shares its addresses, or TRACE32 gives no state |

Unknown lines stay in the total. Leaving them out would make coverage look better than it is.

| Figure | Definition |
|---|---|
| Lines reached | Lines that ran or partly ran, divided by all lines with code in the view |
| Branch directions | Directions seen, divided by two per conditional branch. These are branches in the machine code |
| New lines | Lines of a recording that no earlier recording had reached |
| Gaps | Neighbouring missed lines of one function count as one gap |

Coverage says that code ran. It does not say that its result was checked.

## Views

Choose a core, or a shared image to merge the cores that run it. Then open a module and a function to see its source, the state of each line, the recordings that reached it and the reasons.

A project total counts a shared image once.

Select a column header to sort a table by it. Numbers start with the largest and text with A. The second click turns the order around, and the third brings back the first order. Rows without a value stay at the end. The order stays when you open a module.

## Category colors

Each category of the [triage policy](triage.md) has one fixed color, which is the same on every screen and always shown with its name.

| Place | What the color shows |
|---|---|
| Lines by category | The share of each category in all lines with code. The legend lists every category that is allowed in the project setup. Select one to filter the source by it |
| Modules and functions | **Main reason** and the left edge show the category with the most missed lines, and its share of them. **Lines** shows the whole split and the number of lines with code |
| Source | A missed line has the color and name of its category |

Green is for lines that ran, and pale green for those that ran partly. Gray means **Not explained yet**, and hatched gray means that the agent or a person looked at the lines and the reason is still unknown. Pale gray lines cannot be judged, because there is no complete recording or an overlay is unclear. They become the main reason only when no line is known to be missed. A line gets a category color only when it is a proven miss.

Removing a recording recalculates every view. Reports as HTML or Excel hold no source text, so they can be sent to people without access to the code.

## Gap review

The queue lists the most useful gaps first: those in functions that ran partly come before functions that never ran. Choose **By function** or **By file**, and then one from the list, which holds only those with gaps. You can also show only the gaps that need review, or those without a reason. The queue stays empty until a complete recording proves a miss.

| Action | Effect |
|---|---|
| Accept | Confirms the answer of the agent |
| Reject | The answer no longer counts, and the gap is open again |
| Save decision | Sets a category and a note of your own, under **Assign a category** or **Override category** |
| Remove decision | Takes back a decision of a person |

A classification by a person always wins over the agent. A finding belongs to the exact lines of its gap. When a later recording reaches some of them, the rest is a new gap without a reason. When all are reached, the finding is closed.

[Triage policy](triage.md) explains the categories and how to start the agent. **Propose a test** at an accepted gap starts the [test writer](test-writer.md).

Code: `api/coverage.py`, `coverage/`, `gaps.py`, `report.py`, `ui/src/features/coverage`.
