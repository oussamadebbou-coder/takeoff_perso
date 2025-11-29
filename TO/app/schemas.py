from __future__ import annotations
from typing import List, Optional, Union, Literal
from pydantic import BaseModel

class EnumConstraint(BaseModel):
    enum: List[str]

class RegexConstraint(BaseModel):
    regex: str

Constraint = Union[EnumConstraint, RegexConstraint]

class FieldDef(BaseModel):
    field: str
    type: Literal["string", "number", "integer", "date", "email", "name", "boolean", "object", "array"] = "string"
    is_mandatory: bool = False
    constraints: Optional[List[Constraint]] = None

class DocDef(BaseModel):
    doc: str
    is_original: bool
    is_cut: bool
    is_multiple: bool
    is_mandatory: bool
    fields: List[FieldDef]

class CreateOperationIn(BaseModel):
    code: str
    label: str
    docs: List[DocDef]

class CreateOperationOut(BaseModel):
    uuid_operation: str
    code: str
    label: str
from typing import List
from pydantic import BaseModel


class ProductReference(BaseModel):
    product: str
    amount: str
    discount: str
    serial_number: str
    quantity: str


class ExtractedFieldsContent(BaseModel):
    OP_SERIALNUMBER: str
    OP_SHOP: str
    product_references: List[ProductReference]=[]


class ParticipationExtracted(BaseModel):
    document_type: str
    fields: ExtractedFieldsContent


class ParticipationOperation(BaseModel):
    code: str


class ParticipationLinkDocument(BaseModel):
    uuid_document: str
    doc_type: str
    filename: str


class ParticipationResponse(BaseModel):
    operation: ParticipationOperation
    participation_link_document: ParticipationLinkDocument
    extracted: ParticipationExtracted


class ExtractedFieldsWrapper(BaseModel):
    participation: ParticipationResponse


class CreateParticipationResponse(BaseModel):
    ExtractedFields: ExtractedFieldsWrapper

    class Config:
        json_schema_extra : {
            "example": {
                "ExtractedFields": {
                    "participation": {
                        "operation": {
                            "code": ""
                        },
                        "participation_link_document": {
                            "uuid_document": "",
                            "doc_type": "",
                            "filename": ""
                        },
                        "extracted": {
                            "document_type": "",
                            "fields": {
                                "OP_SERIALNUMBER": "",
                                "OP_SHOP": "",
                                "product_references": [
                                    {
                                        "product": "",
                                        "amount": "",
                                        "discount": "",
                                        "serial_number": "",
                                        "quantity": ""
                                    }
                                ]
                            }
                        }
                    }
                }
            }
        }
