"""Начальные значения позиционных записей управляемой формы платформы 8.3.26.

Получены сравнением синтетических форм. Первый элемент каждой записи — версия.
Имена и коды элементов, служебные узлы, пути и коллекции заполняет form_binary.
Здесь только стандартные свойства, без BSL, макетов и пользовательских данных.
"""

from copy import deepcopy

from mxlbuilder.v8serial import parse

_RECORDS = {
    "Form": '{50,0,0,0,0,1,0,0,00000000-0000-0000-0000-000000000000,1,{1,0},0,0,1,1,1,0,1,0,{0,1,0},{0},1,0,0,"","",0,1,"",0,0,0,0,0,0,3,3,0,0,0,100,1,1,0,0,0,{50,0},1}',
    "Group": '{22,{0,02023637-7868-4a5f-8576-835a76e0c9ba},0,0,0,5,"",{1,0},{1,0},0,1,0,0,0,2,2,{3,4,{0}},{7,3,0,1,100},{0,0,0},1,0,0,1,0,1,0,0,3,3,0}',
    "Bar": '{22,{0,02023637-7868-4a5f-8576-835a76e0c9ba},0,0,0,9,"",{1,0},{1,0},0,1,0,0,0,2,2,{3,4,{0}},{7,3,0,1,100},{0,0,0},1,0,0,1,0,0,0,3,3,0}',
    "Field": '{37,{0,02023637-7868-4a5f-8576-835a76e0c9ba},0,0,0,2,"",1,0,{1,0},{1,0},{0},{0},1,0,2,0,2,{1,0},{1,0},1,1,0,3,0,3,1,3,0,{4,0,{0},"",-1,-1,1,0,""},{4,0,{0},"",-1,-1,1,0,""},{3,4,{0}},{7,3,0,1,100},{3,4,{0}},{3,4,{0}},{3,4,{0}},{7,3,0,1,100},{0,0,0},1,0,{0,1,0},1,0,1,{"Pattern"},{"Pattern"},"","",{0},0,0,1,0,3,3,0,0,0,0}',
    "Button": '{31,{0,02023637-7868-4a5f-8576-835a76e0c9ba},0,0,1,"",{1,0},1,{0,409b9a53-7f7e-4178-86c1-33176c7c7a7a},{0},3,0,0,0,2,2,0,0,0,{3,4,{0}},{3,4,{0}},{3,4,{0}},{7,3,0,1,100},{0,0,0},0,{4,0,{0},"",-1,-1,1,0,""},1,{"Pattern"},"",2,0,1,0,{"U"},1,0,0,1,0,0,0,3,3,3,0,0,1,0,0,0,1,0}',
    "Table": '{55,{0,02023637-7868-4a5f-8576-835a76e0c9ba},0,1,0,"",0,0,1,{1,0},{1,0},{0},0,1,0,0,0,1,1,0,0,0,0,0,1,0,1,1,0,1,2,2,1,1,0,0,0,0,2,0,0,1,1,{0},{4,0,{0},"",-1,-1,1,0,""},{3,4,{0}},{3,4,{0}},{3,4,{0}},{7,3,0,1,100},{3,4,{0}},{7,3,0,1,100},{0,0,0},0,0,1,13,{"U"},{0,1,0},{0},1,0,1,0,0,2,2,1,0,{"Pattern"},"","",2,2,0,1,0,0,0,0,1,0,1,0,1,0,0,1,0,0,1,0,3,3,0,1,0,0,0,0,1,0}',
    "LabelDecoration": '{12,{0,02023637-7868-4a5f-8576-835a76e0c9ba},0,0,0,0,"",{1,0},{1,0},1,0,0,2,2,{3,4,{0}},{7,3,0,1,100},{0,0,0},1,{5,0,0,3,0,{0,1,0},{3,4,{0}},{3,4,{0}},{3,0,{0},0,1,0,48312c09-257f-4b29-b280-284dd89efc1e}},1,0,1,2,{1,{1,0},0},0,1,0,1,0,0,1,0,3,3,0,0}',
    "ExtendedTooltip": '{12,{0,02023637-7868-4a5f-8576-835a76e0c9ba},0,0,0,0,"",{1,0},{1,0},1,0,0,2,2,{3,4,{0}},{7,3,0,1,100},{0,0,0},1,{5,0,0,3,0,{0,1,0},{3,4,{0}},{3,4,{0}},{3,0,{0},0,1,0,48312c09-257f-4b29-b280-284dd89efc1e}},0,1,2,{1,{1,0},0},0,0,1,0,0,1,0,3,3,0,0}',
    "SearchStringAddition": '{5,{0,02023637-7868-4a5f-8576-835a76e0c9ba},0,0,0,0,"",{1,0},{1,0},1,1,0,1,{1,0,2,{3,4,{0}},{3,4,{0}},{3,4,{0}},{7,3,0,1,100},{0,1,0},1,0,0},1,0,1,0,2,{0,0},0,3,3,0}',
    "ViewStatusAddition": '{5,{0,02023637-7868-4a5f-8576-835a76e0c9ba},0,0,0,1,"",{1,0},{1,0},1,1,0,1,{1,0,2,{3,4,{0}},{3,4,{0}},{3,4,{0}},{3,4,{0}},{3,4,{0}},{7,3,0,1,100},{7,3,0,1,100},{3,0,{0},0,1,0,48312c09-257f-4b29-b280-284dd89efc1e},3,{0,1,0},1,0,0},1,0,1,0,2,{0,1},0,3,3,0}',
    "SearchControlAddition": '{5,{0,02023637-7868-4a5f-8576-835a76e0c9ba},0,0,0,2,"",{1,0},{1,0},1,1,0,1,{1,0,{3,4,{0}},{3,4,{0}},{3,4,{0}},{7,3,0,1,100},{0,1,0},1,0,0,2},1,0,1,0,2,{0,2},0,3,3,0}',
}

FIELDS = {
    "InputField": (
        2,
        '{36,{3,0},0,0,2,2,1,2,2,2,2,2,2,2,2,2,{"U"},{"U"},"",0,{4,0,{0},"",-1,-1,1,0,""},0,0,2,3,00000000-0000-0000-0000-000000000000,{5006,0},{0,0},2,{1,0},{1,0},2,1,0,{"Pattern"},1,{0,1,0},{3,4,{0}},{3,4,{0}},{3,4,{0}},{7,3,0,1,100},1,{3,0,0},0,{1,0},2,0,2,0,1,0,0,1,0,0,0,0,0,0,0,0,0,{0},0,{5007,0},0}',
    ),
    "CheckBoxField": (3, "{11,0,{3,4,{0}},{3,4,{0}},0,{1,0},{3,4,{0}},{7,3,0,1,100},0,0,0,2,0}"),
    "LabelField": (
        1,
        "{11,0,0,2,2,2,{1,0},0,{3,4,{0}},{3,4,{0}},{7,3,0,1,100},2,{0,1,0},{3,4,{0}},{3,0,{0},0,1,0,48312c09-257f-4b29-b280-284dd89efc1e},1,0,0,1,0}",
    ),
    "RadioButtonField": (5, "{8,{3,0},0,{3,4,{0}},{7,3,0,1,100},{3,4,{0}},0,0,{3,4,{0}},0,0,2}"),
    "ProgressBarField": (9, "{4,32,1,1,0,0,100,0,1,0,{3,4,{0}},1,0,0,1,0}"),
    "CalendarField": (
        8,
        "{6,16,9,1,1,0,1,1,10101000000,10101000000,{7,3,0,1,100},{3,4,{0}},0,0,{0,1,0},0,1,1,{3,0,{0},1,1,0,48312c09-257f-4b29-b280-284dd89efc1e},1,0,0,1,0}",
    ),
    "PictureField": (
        4,
        '{10,0,0,1,1,{4,0,{0},"",-1,-1,1,0,""},0,0,0,{1,0},{3,4,{0}},{3,4,{0}},{7,3,0,1,100},{3,0,{0},1,1,0,48312c09-257f-4b29-b280-284dd89efc1e},0,0,{0,1,0},1,0,0,1,0,1,100}',
    ),
    "SpreadSheetDocumentField": (
        6,
        "{13,50,10,1,1,0,0,1,1,0,0,1,0,0,1,{3,4,{0}},1,1,{0,1,0},0,1,0,0,1,0,0,0,0,2,2,1,2}",
    ),
    "TextDocumentField": (
        7,
        "{5,50,10,1,1,0,{3,4,{0}},{3,4,{0}},{3,4,{0}},{7,3,0,1,100},1,0,0,1,0,{0,1,0}}",
    ),
    "HTMLDocumentField": (15, "{3,50,10,{3,4,{0}},0,{0,1,0},1,0,0,1,0,1,1}"),
    "TrackBarField": (10, "{2,32,2,1,0,0,100,1,0,10,5,2,{3,4,{0}},1,0,0,1,0}"),
}

GROUPS = {
    "UsualGroup": (
        5,
        '{29,1,0,2,1,{0},{1,0},{"Pattern"},"",{3,4,{0}},0,0,0,1,{1,0},0,0,3,3,2,0,1,2,{3,4,{0}},0,2,0,2,0}',
    ),
    "Pages": (3, "{4,1,{0,1,0},2,0,1}"),
    "Page": (
        4,
        '{18,{4,0,{0},"",-1,-1,1,0,""},0,0,{0},{1,0},1,{"Pattern"},"",{3,4,{0}},0,0,3,3,0,0,0,0,{3,4,{0}},{7,3,0,1,100}}',
    ),
    "CommandBar": (0, "{1,0,{0}}"),
    "ContextMenu": (8, "{1,1}"),
    "AutoCommandBar": (9, "{0,0,1}"),
}

_DEFAULTS = {key: parse(value)[0] for key, value in _RECORDS.items()}


def record(kind):
    return deepcopy(_DEFAULTS[kind])


EVENTS = {
    "Form": {
        "BeforeReopenFromOtherServer": "07884f97-281c-45ed-bb58-b1df2529c968",
        "OnSaveDataInSettingsAtServer": "1952a54f-35ad-4928-902f-df212ab38ca3",
        "OnReopen": "6b3175a5-c143-4179-a670-ef231dc0a688",
        "OnLoadDataFromSettingsAtServer": "79cea13e-f6fb-4483-905d-713326405771",
        "FillCheckProcessingAtServer": "e73d6384-49d2-4885-a752-a674d6ff7742",
        "BeforeLoadDataFromSettingsAtServer": "e773807c-0c0c-4689-a093-231ddcd6409f",
        "ChoiceProcessing": "1d632984-de3c-4b4b-ad9f-d69682a10182",
        "NotificationProcessing": "3699f6a3-9a2a-4c82-a775-6ff4824a08ca",
        "OnOpen": "3ccc650e-f631-4cae-8e33-3eaac610b5f9",
        "BeforeClose": "52dbb775-1631-4fd5-8c55-1615b5881dac",
        "ExternalEvent": "5426e344-5740-4f23-99c1-99179a200dc5",
        "OnCreateAtServer": "9f2e5ddb-3492-4f5d-8f0d-416b8d1d5c5b",
        "OnClose": "ca21cd18-35b2-4281-b5c8-016ecc8da8ac",
        "OnReopenFromOtherServer": "14e2ecfe-38f1-402c-8107-44c13851e739",
        "OnChangeDisplaySettings": "b98da5a8-349c-4159-a6a8-17a34ceb10ec",
        "OnMainServerAvailabilityChange": "d6b86f20-722b-4fe6-83fa-85c6aa4c1fe5",
        "OnPasteFromClipboard": "2c5f182c-1a2b-4fe1-a340-71979d5c39a8",
        "NewWriteProcessing": "3b644f4f-055f-4808-bdc6-a50ce895e4d9",
        "URLListGetProcessing": "44498116-1641-4bfa-ae33-86e53c205797",
        "CollaborationSystemUsersAutoComplete": "54bc68a5-4ffc-430c-8dd7-2d07cbb48ae5",
        "URLGetProcessing": "674956b3-e469-4fdc-acf5-24ebf88cf7ab",
        "NavigationProcessing": "93dfba16-26db-46f8-acb5-4f92f50c855f",
        "CollaborationSystemUsersChoiceFormGetProcessing": "a00bb88f-4de1-4a8f-a720-1bc9b74689db",
        "ActivationProcessing": "b47699e1-b5d8-4c8a-91e9-183dec5820f5",
        "URLProcessing": "e0cd9bdf-88fa-428c-9f1f-86f7f73b11e2",
        "AddInDetachmentOnError": "ecc0d8bf-c3da-4af5-a7ec-836635143bf9",
    },
    "Field": {"OnChange": "fe115cc8-9e33-4684-a166-bd5136fe7a9f"},
    "InputField": {
        "StartListChoice": "b3b65989-73ac-4db3-b6cb-398cb41a062f",
        "AutoComplete": "178a97c4-0ffe-4fcc-93e6-505369939da5",
        "StartChoice": "1960479b-4d89-4eba-8b39-0aa802020558",
        "Opening": "ac5a9c5a-5f1d-4fc5-b88c-a187038c16d1",
        "Clearing": "b50dc41b-c15a-4ebe-a17f-d01e51c47de6",
        "TextEditEnd": "c331eb1b-d32b-4533-844c-1276600b64e3",
        "ChoiceProcessing": "f72043b8-2d79-414e-bc4e-3972fe9dbca1",
        "EditTextChange": "14256303-d2b7-4a58-bfab-e77493d10a59",
        "MultipleValueURLProcessing": "26b8cded-3de1-4118-90ea-08e3cde193ec",
        "MultipleValuesDelete": "49ede602-af78-4a50-b821-ec81f6778f2d",
        "MultipleValuesAdd": "9d59f117-9183-4044-be98-829c9cd48754",
        "MultipleValueOpening": "e6e68c5f-dc83-43c1-b6ca-438be00b77c1",
        "Tuning": "70636369-514c-4662-977e-1c3976c9756c",
        "Creating": "aeba313d-c467-44b3-b4a2-956340932c8f",
        "CommandGenerateProcessing": "f75a0501-1b1e-4107-b3c8-d42cf3c76f78",
    },
    "Table": {
        "DragCheck": "0d644ff6-443b-4390-86fa-7f9105e42711",
        "BeforeEditEnd": "4d88756d-bad4-4fde-92e1-c1f1402ac6b2",
        "DragStart": "6d4d6747-a823-4f61-ab31-a426572f2c6c",
        "OnActivateField": "6e973761-8683-47fa-a609-4e230950294d",
        "BeforeExpand": "7c39b7bc-db0f-4410-9d98-8e5b7896995e",
        "Drag": "8ad48496-8d0b-4f6c-ae48-99d95227884b",
        "BeforeCollapse": "a7a9dc42-29b6-4c5b-8980-6d0b87149bdd",
        "BeforeRowChange": "ab930362-ff94-4dcb-ad16-188805d23e3c",
        "OnStartEdit": "b3c10170-c5ff-4cba-b537-679e1c872b45",
        "OnActivateCell": "f228b12f-d892-4925-b338-695617357b32",
        "OnChange": "fe115cc8-9e33-4684-a166-bd5136fe7a9f",
        "OnEditEnd": "01d80ddd-dce5-4db3-beb5-f63c97cb05b9",
        "Selection": "1282f000-23b6-4887-87f4-9e8e79db3d32",
        "BeforeAddRow": "2391e7b8-7235-45d7-ab7e-6ff3dc086396",
        "BeforeDeleteRow": "2ccfdec5-583d-4eca-8319-e55de492665a",
        "OnActivateRow": "60edb81d-887b-478e-94ee-7fef2b13393d",
        "AfterDeleteRow": "de65638d-a806-4a76-bc10-f62bbc86e0e7",
        "OnCurrentParentChange": "2971b9a9-1724-4f34-aaa4-f3db584c3ca0",
        "ChoiceProcessing": "8bfdb5eb-62dc-4851-8a2c-e983526356bf",
        "ValueChoice": "0d8cf5b0-55eb-4d1e-960a-22c160210945",
        "DragEnd": "cb286ab3-3a1c-40d2-a232-6e64f624ccec",
        "NewWriteProcessing": "ce67decf-16b8-4d61-b347-4e6a063580dc",
        "RefreshRequestProcessing": "ff33c4d6-a0db-4906-992e-37b3f44cd97a",
    },
    "Pages": {"OnCurrentPageChange": "526c501f-ed3f-4db4-8731-fd0324707501"},
    "LabelDecoration": {
        "Click": "11707a99-4eb9-4373-bc8c-84891483a034",
        "URLProcessing": "d710ea07-5c96-4c43-ab6e-e138d3653780",
    },
    "LabelField": {
        "URLProcessing": "509eca20-d6e4-4fef-a0f8-3a6b44c64178",
        "Click": "eba5f295-c611-4dd9-84b5-22911ad60c53",
    },
    "CalendarField": {
        "DragCheck": "0d644ff6-443b-4390-86fa-7f9105e42711",
        "Selection": "2feb1ee9-b750-4352-bb4c-67ba1c608dc6",
        "OnActivateDate": "3793cac5-9f9a-4b7c-adda-386e5cccf794",
        "DragStart": "6d4d6747-a823-4f61-ab31-a426572f2c6c",
        "Drag": "8ad48496-8d0b-4f6c-ae48-99d95227884b",
        "DragEnd": "cb286ab3-3a1c-40d2-a232-6e64f624ccec",
        "OnPeriodOutput": "1490ede6-6f33-4c6d-b971-53b2541331ea",
    },
    "PictureField": {
        "DragCheck": "0d644ff6-443b-4390-86fa-7f9105e42711",
        "DragStart": "6d4d6747-a823-4f61-ab31-a426572f2c6c",
        "Drag": "8ad48496-8d0b-4f6c-ae48-99d95227884b",
        "Click": "996b8c30-7a89-4973-8d56-2c9ce2976695",
        "DragEnd": "cb286ab3-3a1c-40d2-a232-6e64f624ccec",
    },
    "SpreadSheetDocumentField": {
        "URLProcessing": "06d41ccc-4e8a-46f8-aeff-b3303cf753d2",
        "AdditionalDetailProcessing": "0b8dc702-d001-4637-a215-9f35613e096c",
        "DragCheck": "0d644ff6-443b-4390-86fa-7f9105e42711",
        "OnActivate": "2042ec93-3108-4190-b767-ec6c10dd9ff4",
        "Selection": "22287505-97d8-4258-a318-209e2493f7eb",
        "DetailProcessing": "2988b2a5-c887-4928-94ae-5d0c9c31e999",
        "BeforePrint": "61455593-0982-4415-bc2e-2e8722a7abd0",
        "DragStart": "6d4d6747-a823-4f61-ab31-a426572f2c6c",
        "Drag": "8ad48496-8d0b-4f6c-ae48-99d95227884b",
        "DragEnd": "cb286ab3-3a1c-40d2-a232-6e64f624ccec",
        "AfterWrite": "b4fef3a2-96cf-4516-9d34-bb5e2b6f6c37",
        "BeforeWrite": "b7646583-04d3-4905-8f04-8985914bd1b7",
    },
    "TextDocumentField": {
        "BeforePrint": "07bce1ff-4a02-449a-adc6-11a68874b05f",
        "BeforeWrite": "1752eab7-81d6-405b-bc3f-55ecac8b3abf",
        "AfterWrite": "c96ad2e2-0951-40f2-99c5-c8275587aa9c",
    },
    "HTMLDocumentField": {
        "DocumentComplete": "53325f0c-b112-4c44-ab12-5d1ee0b1f07b",
        "BeforePrint": "7de586c4-b5b7-40f7-917f-8049b127e015",
        "OnClick": "da8dfb86-c5d1-4e35-a8a4-01b167a60ad3",
        "BeforeWrite": "5f7d65ff-1edd-42f0-ab71-ea34c868be3b",
        "AfterWrite": "c1be6099-9289-432b-8305-6d07a2a6131f",
    },
}
