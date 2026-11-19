#include "UI/SArtRuleTree.h"

#include "Rules/ArtRuleLibrary.h"
#include "Styling/AppStyle.h"
#include "Widgets/Input/SSearchBox.h"
#include "Widgets/Layout/SBox.h"
#include "Widgets/SBoxPanel.h"
#include "Widgets/Text/STextBlock.h"
#include "Widgets/Views/STableRow.h"

#define LOCTEXT_NAMESPACE "SArtRuleTree"

namespace
{
using FItemPtr = TSharedPtr<FArtRuleTreeItem>;

FItemPtr MakeItem(FArtRuleTreeItem::EKind Kind, const FText& Label, const FString& Id)
{
    FItemPtr Item = MakeShared<FArtRuleTreeItem>();
    Item->Kind = Kind;
    Item->Label = Label;
    Item->Id = Id;
    return Item;
}

FItemPtr MakeRuleItem(const FArtRule& Rule)
{
    FString Label = Rule.DisplayName.IsEmpty() || Rule.DisplayName == Rule.RuleId
        ? Rule.RuleId
        : FString::Printf(TEXT("%s — %s"), *Rule.RuleId, *Rule.DisplayName);
    if (!Rule.bActive)
    {
        Label += TEXT("（试运行）");
    }
    FItemPtr Item = MakeItem(FArtRuleTreeItem::EKind::Rule, FText::FromString(Label), Rule.RuleId);
    Item->bDimmed = !Rule.bEnabled;
    return Item;
}

/** Folders first (by name), then rules by folder_order and id. */
void SortChildren(FItemPtr Item, const TMap<FString, int32>& Order)
{
    Item->Children.Sort([&Order](const FItemPtr& A, const FItemPtr& B)
    {
        if (A->Kind != B->Kind)
        {
            return A->Kind == FArtRuleTreeItem::EKind::Folder;
        }
        const int32 OrderA = A->Kind == FArtRuleTreeItem::EKind::Rule ? Order.FindRef(A->Id) : 0;
        const int32 OrderB = B->Kind == FArtRuleTreeItem::EKind::Rule ? Order.FindRef(B->Id) : 0;
        return OrderA != OrderB ? OrderA < OrderB : A->Id < B->Id;
    });
    for (const FItemPtr& Child : Item->Children)
    {
        SortChildren(Child, Order);
    }
}

FItemPtr FindOrAddFolder(FItemPtr Parent, const FString& Path, const FString& Name)
{
    for (const FItemPtr& Child : Parent->Children)
    {
        if (Child->Kind == FArtRuleTreeItem::EKind::Folder && Child->Id == Path)
        {
            return Child;
        }
    }
    FItemPtr Folder = MakeItem(FArtRuleTreeItem::EKind::Folder, FText::FromString(Name), Path);
    Parent->Children.Add(Folder);
    return Folder;
}
}

void SArtRuleTree::Construct(const FArguments& InArgs)
{
    OnItemSelected = InArgs._OnItemSelected;
    ChildSlot
    [
        SNew(SVerticalBox)
        + SVerticalBox::Slot()
        .AutoHeight()
        .Padding(0.0f, 0.0f, 0.0f, 4.0f)
        [
            SNew(SSearchBox)
            .HintText(LOCTEXT("SearchHint", "搜索规则 id / 显示名"))
            .OnTextChanged(this, &SArtRuleTree::OnFilterChanged)
        ]
        + SVerticalBox::Slot()
        .FillHeight(1.0f)
        [
            SAssignNew(TreeView, STreeView<FItemPtr>)
            .TreeItemsSource(&Roots)
            .SelectionMode(ESelectionMode::Single)
            .OnGenerateRow(this, &SArtRuleTree::OnGenerateRow)
            .OnGetChildren(this, &SArtRuleTree::OnGetChildren)
            .OnSelectionChanged(this, &SArtRuleTree::OnSelectionChanged)
        ]
    ];
}

void SArtRuleTree::Refresh(const FArtRuleLibrary& InLibrary)
{
    Library = &InLibrary;
    Rebuild();
}

void SArtRuleTree::OnFilterChanged(const FText& Text)
{
    FilterText = Text.ToString().TrimStartAndEnd();
    Rebuild();
}

void SArtRuleTree::Rebuild()
{
    Roots.Reset();
    if (!Library)
    {
        TreeView->RequestTreeRefresh();
        return;
    }

    auto Matches = [this](const FArtRule& Rule)
    {
        return FilterText.IsEmpty() || Rule.RuleId.Contains(FilterText) || Rule.DisplayName.Contains(FilterText);
    };

    FItemPtr Folders = MakeItem(FArtRuleTreeItem::EKind::Category, LOCTEXT("Folders", "规则文件夹"), FString());
    TMap<FString, FItemPtr> Groups;
    TMap<FString, int32> Order;
    for (const TPair<FString, FArtRuleEntry>& Pair : Library->GetRules())
    {
        const FArtRule& Rule = Pair.Value.Rule;
        Order.Add(Rule.RuleId, Rule.FolderOrder);
        if (!Matches(Rule))
        {
            continue;
        }
        FItemPtr Parent = Folders;
        FString Path;
        TArray<FString> Parts;
        Rule.Folder.ParseIntoArray(Parts, TEXT("/"));
        for (const FString& Part : Parts)
        {
            Path = Path.IsEmpty() ? Part : Path + TEXT("/") + Part;
            Parent = FindOrAddFolder(Parent, Path, Part);
        }
        Parent->Children.Add(MakeRuleItem(Rule));
        for (const FString& Group : Rule.Groups)
        {
            FItemPtr& GroupItem = Groups.FindOrAdd(Group);
            if (!GroupItem)
            {
                GroupItem = MakeItem(FArtRuleTreeItem::EKind::Group, FText::FromString(Group), Group);
            }
            GroupItem->Children.Add(MakeRuleItem(Rule));
        }
    }
    SortChildren(Folders, Order);

    FItemPtr GroupRoot = MakeItem(FArtRuleTreeItem::EKind::Category, LOCTEXT("Groups", "规则组"), FString());
    Groups.KeySort(TLess<FString>());
    for (TPair<FString, FItemPtr>& Pair : Groups)
    {
        SortChildren(Pair.Value, Order);
        GroupRoot->Children.Add(Pair.Value);
    }

    FItemPtr SetRoot = MakeItem(FArtRuleTreeItem::EKind::Category, LOCTEXT("Sets", "规则集"), FString());
    TArray<FString> SetIds;
    Library->GetSets().GetKeys(SetIds);
    SetIds.Sort();
    for (const FString& SetId : SetIds)
    {
        const FArtRuleSet& Set = Library->GetSets()[SetId].Set;
        FItemPtr SetItem = MakeItem(FArtRuleTreeItem::EKind::Set,
            FText::FromString(Set.DisplayName.IsEmpty() ? SetId : FString::Printf(TEXT("%s — %s"), *SetId, *Set.DisplayName)),
            SetId);
        for (const FString& RuleId : Library->ExpandRuleSet(Set))
        {
            const FArtRule& Rule = Library->GetRules()[RuleId].Rule;
            if (Matches(Rule))
            {
                SetItem->Children.Add(MakeRuleItem(Rule));
            }
        }
        if (FilterText.IsEmpty() || SetItem->Children.Num() > 0)
        {
            SetRoot->Children.Add(SetItem);
        }
    }

    Roots = {Folders, GroupRoot, SetRoot};
    TreeView->RequestTreeRefresh();
    ExpandAll(Roots, !FilterText.IsEmpty());
}

void SArtRuleTree::ExpandAll(const TArray<FItemPtr>& Items, bool bRecursive)
{
    for (const FItemPtr& Item : Items)
    {
        TreeView->SetItemExpansion(Item, true);
        if (bRecursive)
        {
            ExpandAll(Item->Children, true);
        }
    }
}

TSharedRef<ITableRow> SArtRuleTree::OnGenerateRow(FItemPtr Item, const TSharedRef<STableViewBase>& Owner)
{
    const bool bCategory = Item->Kind == FArtRuleTreeItem::EKind::Category;
    return SNew(STableRow<FItemPtr>, Owner)
        [
            SNew(STextBlock)
            .Text(Item->Label)
            .Font(bCategory ? FAppStyle::GetFontStyle("BoldFont") : FAppStyle::GetFontStyle("NormalFont"))
            .ColorAndOpacity(Item->bDimmed ? FSlateColor::UseSubduedForeground() : FSlateColor::UseForeground())
            .ToolTipText(Item->Kind == FArtRuleTreeItem::EKind::Rule && Item->bDimmed
                ? LOCTEXT("DisabledRule", "已停用") : FText::GetEmpty())
        ];
}

void SArtRuleTree::OnGetChildren(FItemPtr Item, TArray<FItemPtr>& OutChildren)
{
    OutChildren = Item->Children;
}

void SArtRuleTree::OnSelectionChanged(FItemPtr Item, ESelectInfo::Type SelectInfo)
{
    if (SelectInfo != ESelectInfo::Direct && Item.IsValid())
    {
        OnItemSelected.ExecuteIfBound(Item);
    }
}

FItemPtr SArtRuleTree::FindRule(const TArray<FItemPtr>& Items, const FString& RuleId) const
{
    for (const FItemPtr& Item : Items)
    {
        if (Item->Kind == FArtRuleTreeItem::EKind::Rule && Item->Id == RuleId)
        {
            return Item;
        }
        if (FItemPtr Found = FindRule(Item->Children, RuleId))
        {
            return Found;
        }
    }
    return nullptr;
}

void SArtRuleTree::SelectRule(const FString& RuleId)
{
    const FItemPtr Item = RuleId.IsEmpty() ? nullptr : FindRule(Roots, RuleId);
    if (Item)
    {
        TreeView->SetSelection(Item, ESelectInfo::Direct);
        TreeView->RequestScrollIntoView(Item);
    }
    else
    {
        TreeView->ClearSelection();
    }
}

#undef LOCTEXT_NAMESPACE
