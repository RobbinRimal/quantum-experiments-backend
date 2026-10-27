from dataclasses import dataclass, field
from typing import ClassVar,Optional

@dataclass
class Q_Data:
    _total_qbits:ClassVar[Optional[int]]=None
    gate_name: str
    qbits_index: list[int] = field(default_factory=list)
    params: list[float] = field(default_factory=list)

    @classmethod
    def initilize_circuit_size(cls , size:int):
        cls.total_qbits=size


    @property
    def total_qbits(self)->int:
        if self.__class__.total_qbits is None:
            raise ValueError("Q_Data.total_qbits must be initialized before accessing!")
        return self.__class__._total_qbits

        
        
        
        
        
